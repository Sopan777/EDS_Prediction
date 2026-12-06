"""
apps/crin/api_views.py
======================
REST API views for the CRIN module (Customer Rejection Investigation and Notification).
Provides 100% contract parity with CRI endpoints for extraction, prediction, and live editing.
All persistence operations are routed exclusively to crin_lab.db.
"""

import json
import uuid
from datetime import datetime
from services.rules.labels import apply_labels
from pathlib import Path
from django.http import JsonResponse, HttpRequest
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from apps.crin.models import CRINAnalysisHistory, CRINAuditLog
from services.crin.engine import (
    run_crin_prediction,
    predict_single_crin_spectrum_full,
)
from services.eds.extractor import extract_all_spectra_from_file
from services.eds.report_sites import apply_report_sites
from services.audit.identity import actor_from_request, verified_name
from apps.analyzer.report_editor_views import keep_report_source
from crin_engine.reference_loader import (
    load_crin_components,
    load_crin_nap_stations,
    save_crin_component_customization,
)


@method_decorator(csrf_exempt, name='dispatch')
class CRINAnalyzeAPIView(View):
    """
    POST /api/crin/analyze: runs CRIN prediction on one or more spectra,
    accepting either file upload (.pdf, .docx, .doc, .xlsx, .xls, .csv, .json)
    or a JSON body with spectra. Returns the result object directly matching CRI.
    """
    def post(self, request: HttpRequest) -> JsonResponse:
        try:
            uploaded_file = request.FILES.get('file')
            declared_material = request.POST.get('declared_material', '').strip() or None

            if uploaded_file:
                file_bytes = uploaded_file.read()
                spectra, analysed_elements, metadata = extract_all_spectra_from_file(
                    file_bytes, uploaded_file.name
                )
                if not spectra:
                    return JsonResponse({'error': 'No spectra found in uploaded file'}, status=400)
                # group spectra by the analyst's particle sites (same grouping the model was trained on)
                metadata = metadata or {}
                sites = apply_report_sites(file_bytes, spectra, metadata)
                if sites:
                    metadata['particleGrouping'] = sites

                result = run_crin_prediction(
                    spectra=spectra,
                    declared_material=declared_material,
                    filename=uploaded_file.name,
                    source_type='file',
                    file_metadata=metadata,
                )
                result = apply_labels('crin', result)
                result['reportSource'] = keep_report_source(result.get('analysisId'), 'crin', uploaded_file.name, file_bytes)
                return JsonResponse(result)

            # JSON payload path (Manual elements or client-supplied spectra)
            body = {}
            if request.content_type and 'application/json' in request.content_type:
                body = json.loads(request.body.decode('utf-8'))
            else:
                raw_json = request.POST.get('data') or request.POST.get('payload')
                body = json.loads(raw_json) if raw_json else request.POST.dict()

            spectra = body.get('spectra')
            if not spectra:
                raw_vals = body.get('values') or body.get('composition') or body
                if isinstance(raw_vals, dict):
                    spectra = [raw_vals]
                else:
                    return JsonResponse({'error': 'No valid spectral composition provided'}, status=400)

            case_info = {
                'case_reference': body.get('case_reference') or body.get('caseRef'),
                'injector_model': body.get('injector_model') or body.get('injectorModel'),
                'particle_location': body.get('particle_location') or body.get('location'),
                'length_um': float(body['length_um']) if body.get('length_um') else None,
                'width_um': float(body['width_um']) if body.get('width_um') else None,
                'thickness_um': float(body['thickness_um']) if body.get('thickness_um') else None,
            }

            filename = body.get('filename') or 'Manual CRIN Entry'
            declared_mat = body.get('declared_material') or declared_material

            # per-spectrum site names keep the particle grouping of an extracted report
            # (results "Re-Predict All", analyzer after extraction); without them all
            # spectra form one particle
            details = body.get('spectra_details')
            file_metadata = {'spectra_details': details if isinstance(details, list) else []}

            result = run_crin_prediction(
                spectra=spectra,
                declared_material=declared_mat,
                case_info=case_info,
                filename=filename,
                source_type=body.get('source_type', 'manual'),
                file_metadata=file_metadata,
            )
            result = apply_labels('crin', result)
            return JsonResponse(result)

        except Exception as err:
            return JsonResponse({'error': f'CRIN Prediction failed: {str(err)}'}, status=500)


@method_decorator(csrf_exempt, name='dispatch')
class CRINExtractAPIView(View):
    """
    POST /api/crin/extract: extracts spectra from an uploaded SEM/EDS report.
    Supports PDF (.pdf), Word (.docx, .doc), and Excel (.xlsx, .xls).
    """
    def post(self, request: HttpRequest) -> JsonResponse:
        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return JsonResponse({'error': 'No file uploaded'}, status=400)
        try:
            file_bytes = uploaded_file.read()
            spectra, elements, metadata = extract_all_spectra_from_file(
                file_bytes, uploaded_file.name
            )
            metadata = metadata or {}
            sites = apply_report_sites(file_bytes, spectra, metadata)
            if sites:
                metadata['particleGrouping'] = sites
            return JsonResponse({
                'status': 'ok',
                'filename': uploaded_file.name,
                'spectra_count': len(spectra),
                'spectra': spectra,
                'analysed_elements': elements,
                'metadata': metadata,
            })
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=400)


@method_decorator(csrf_exempt, name='dispatch')
class CRINPredictSingleSpectrumAPIView(View):
    """
    POST /api/crin/predict-spectrum: live re-predicts a single edited spectrum
    on the CRIN results page. Updates the saved record in crin_lab.db if analysis_id is provided.
    """
    def post(self, request: HttpRequest) -> JsonResponse:
        try:
            body = json.loads(request.body.decode('utf-8'))
            spec_index = int(body.get('spectrumIndex', body.get('index', 1)))
            clean_spec = body.get('spectrum', body.get('composition', body.get('values', {})))
            declared_mat = body.get('declared_material')
            meta = body.get('metadata', {})
            analysis_id = body.get('analysis_id')

            spec_result = predict_single_crin_spectrum_full(
                spec=clean_spec,
                spec_index=spec_index,
                meta=meta,
                location_hint=body.get('location') or meta.get('location'),
            )
            spec_result = apply_labels('crin', spec_result)

            if analysis_id:
                try:
                    rec = CRINAnalysisHistory.objects.using('crin').filter(id=analysis_id).first()
                    if rec:
                        full_db = rec.get_full_result() or {}
                        if isinstance(full_db.get('perSpectrum'), list):
                            idx_0 = spec_index - 1
                            if 0 <= idx_0 < len(full_db['perSpectrum']):
                                full_db['perSpectrum'][idx_0] = spec_result
                                if isinstance(full_db.get('allSpectra'), list) and idx_0 < len(full_db['allSpectra']):
                                    full_db['allSpectra'][idx_0] = clean_spec
                                rec.full_result_json = json.dumps(full_db)
                                rec.save(using='crin', update_fields=['full_result_json'])
                except Exception as update_err:
                    print(f"Warning: Failed to update crin_lab.db record on edit: {update_err}")

            return JsonResponse({
                'status': 'ok',
                'spectrumResult': spec_result,
                **spec_result,
            })
        except Exception as err:
            return JsonResponse({'error': f'Failed to predict edited spectrum: {str(err)}'}, status=500)


@method_decorator(csrf_exempt, name='dispatch')
class CRINHistoryAPIView(View):
    """GET /api/crin/history: lists historical CRIN analyses from crin_lab.db."""
    def get(self, request: HttpRequest) -> JsonResponse:
        records = list(CRINAnalysisHistory.objects.using('crin').all()[:100])
        data = []
        for r in records:
            data.append({
                'id': r.id,
                'timestamp': r.timestamp,
                'caseReference': r.case_reference,
                'injectorModel': r.injector_model,
                'location': r.particle_location,
                'decision': r.decision,
                'primaryComponent': r.primary_component,
                'materialGrade': r.material_grade,
                'compatibilityPct': r.compatibility_pct,
                'napSource': r.probable_nap_source,
                'spectraCount': r.spectra_count,
            })
        return JsonResponse({'status': 'ok', 'count': len(data), 'analyses': data})


@method_decorator(csrf_exempt, name='dispatch')
class CRINComponentsAPIView(View):
    """GET /api/crin/components: retrieve or update CRIN component knowledge base."""
    def get(self, request: HttpRequest, cid: str = None) -> JsonResponse:
        kb = load_crin_components()
        target_cid = cid or request.GET.get('cid')
        if target_cid:
            comp = kb.get("components", {}).get(target_cid)
            if comp:
                return JsonResponse({'status': 'ok', 'component': comp})
            return JsonResponse({'error': f'Component {target_cid} not found'}, status=404)
        return JsonResponse({
            'status': 'ok',
            'kb': kb,
            'components': list(kb.get("components", {}).values()),
            'total_components': len(kb.get("components", {})),
        })

    def put(self, request: HttpRequest, cid: str = None) -> JsonResponse:
        try:
            data = json.loads(request.body.decode('utf-8'))
            target_cid = cid or data.get('component_id')
            if not target_cid:
                return JsonResponse({'error': 'component_id required'}, status=400)
            ok = save_crin_component_customization(target_cid, data)
            if ok:
                return JsonResponse({'status': 'ok', 'message': f'Component {target_cid} updated'})
            return JsonResponse({'error': f'Component {target_cid} not found'}, status=404)
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=400)


@method_decorator(csrf_exempt, name='dispatch')
class CRINMaterialFamiliesAPIView(View):
    """GET /api/crin/families: retrieve CRIN material families."""
    def get(self, request: HttpRequest, fid: str = None) -> JsonResponse:
        from crin_engine.reference_loader import load_crin_material_families
        kb = load_crin_material_families()
        families = kb.get("families", {})
        target_fid = fid or request.GET.get('fid')
        if target_fid:
            fdef = families.get(target_fid)
            if fdef:
                return JsonResponse({'status': 'ok', 'family': fdef})
            return JsonResponse({'error': f'Family {target_fid} not found'}, status=404)
        return JsonResponse({
            'status': 'ok',
            'families': list(families.values()),
            'total_families': len(families),
        })


@method_decorator(csrf_exempt, name='dispatch')
class CRINFeedbackAPIView(View):
    """POST /api/crin/feedback: logs analyst feedback/correction in crin_lab.db."""
    def post(self, request: HttpRequest) -> JsonResponse:
        try:
            body = json.loads(request.body.decode('utf-8'))
            # Log in CRINAuditLog
            CRINAuditLog.objects.using('crin').create(
                id=f"audit_{uuid.uuid4().hex[:12]}",
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                user_id=actor_from_request(request).id[:64] if actor_from_request(request).verified else "lead_metallurgist",
                user_name=verified_name(request, body.get('analyst_name'), 'Lead Metallurgist'),
                user_role=actor_from_request(request).role or "Metallurgist",
                action=f"Correction logged: {body.get('confirmed_component')}",
                action_type="feedback_correction",
                entity_id=body.get('analysis_id'),
                details_json=json.dumps(body),
                impact_type="positive"
            )
            return JsonResponse({'status': 'ok', 'message': 'Feedback logged to crin_lab.db'})
        except Exception as err:
            return JsonResponse({'error': str(err)}, status=400)


def crin_health_api(request: HttpRequest) -> JsonResponse:
    """GET /api/crin/health: CRIN readiness (database, model, storage); 503 when degraded."""
    from services.health import readiness

    result = readiness("crin") | {'module': 'CRIN', 'version': '1.0.0'}
    return JsonResponse(result, status=200 if result['status'] == 'ok' else 503)
