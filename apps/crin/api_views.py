"""
apps/crin/api_views.py
======================
REST API views for the CRIN module (Customer Rejection Investigation and Notification).
All operations are routed to crin_lab.db.
"""

import json
from django.http import JsonResponse, HttpRequest
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from apps.crin.models import CRINAnalysisHistory
from services.crin.engine import run_crin_prediction
from services.eds.extractor import extract_all_spectra_from_file
from crin_engine.reference_loader import (
    load_crin_components,
    load_crin_nap_stations,
    save_crin_component_customization
)

@method_decorator(csrf_exempt, name='dispatch')
class CRINAnalyzeAPIView(View):
    """POST /api/crin/analyze: runs CRIN prediction on one or more spectra."""
    def post(self, request: HttpRequest) -> JsonResponse:
        try:
            if request.content_type and 'application/json' in request.content_type:
                payload = json.loads(request.body.decode('utf-8'))
            else:
                raw_json = request.POST.get('data') or request.POST.get('payload')
                payload = json.loads(raw_json) if raw_json else request.POST.dict()

            spectra = payload.get('spectra')
            if not spectra:
                raw_vals = payload.get('values') or payload.get('composition') or payload
                spectra = [{'values': raw_vals}]

            case_info = {
                'case_reference': payload.get('case_reference') or payload.get('caseRef') or 'CRIN-INV',
                'injector_model': payload.get('injector_model') or payload.get('injectorModel') or '',
                'particle_location': payload.get('particle_location') or payload.get('location') or '',
                'length_um': float(payload['length_um']) if payload.get('length_um') else None,
                'width_um': float(payload['width_um']) if payload.get('width_um') else None,
                'thickness_um': float(payload['thickness_um']) if payload.get('thickness_um') else None,
            }

            filename = payload.get('filename')
            result = run_crin_prediction(spectra, case_info=case_info, filename=filename, source_type=payload.get('source_type', 'manual'))
            return JsonResponse({'status': 'ok', 'result': result, 'data': result})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@method_decorator(csrf_exempt, name='dispatch')
class CRINExtractAPIView(View):
    """POST /api/crin/extract: extracts spectra from an uploaded SEM/EDS file."""
    def post(self, request: HttpRequest) -> JsonResponse:
        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return JsonResponse({'status': 'error', 'message': 'No file uploaded'}, status=400)
        try:
            spectra, metadata = extract_all_spectra_from_file(uploaded_file)
            return JsonResponse({
                'status': 'ok',
                'filename': uploaded_file.name,
                'spectraCount': len(spectra),
                'spectra': spectra,
                'metadata': metadata
            })
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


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
                'spectraCount': r.spectra_count
            })
        return JsonResponse({'status': 'ok', 'count': len(data), 'analyses': data})


@method_decorator(csrf_exempt, name='dispatch')
class CRINComponentsAPIView(View):
    """GET /api/crin/components: retrieve or update CRIN component knowledge base."""
    def get(self, request: HttpRequest) -> JsonResponse:
        kb = load_crin_components()
        return JsonResponse({'status': 'ok', 'kb': kb})

    def put(self, request: HttpRequest) -> JsonResponse:
        try:
            data = json.loads(request.body.decode('utf-8'))
            cid = data.get('component_id')
            if not cid:
                return JsonResponse({'status': 'error', 'message': 'component_id required'}, status=400)
            ok = save_crin_component_customization(cid, data)
            if ok:
                return JsonResponse({'status': 'ok', 'message': f'Component {cid} updated'})
            return JsonResponse({'status': 'error', 'message': f'Component {cid} not found'}, status=404)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


def crin_health_api(request: HttpRequest) -> JsonResponse:
    """GET /api/crin/health."""
    return JsonResponse({'status': 'ok', 'module': 'CRIN', 'version': '1.0.0'})
