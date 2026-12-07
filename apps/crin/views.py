"""
apps/crin/views.py
==================
Full-stack Django template views for the CRIN workspace (Customer Rejection
Investigation and Notification) at NaP.
Designed with 100% visual and functional parity with the CRI system.
"""

import json
import logging
from django.shortcuts import render, redirect
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import HttpRequest, HttpResponse, Http404

from apps.crin.models import CRINAnalysisHistory, CRINAuditLog
from crin_engine.reference_loader import load_crin_components, load_crin_material_families, load_crin_nap_stations
from services.eds.extractor import get_dataset_supported_elements

logger = logging.getLogger("dhatu_bodh")

def get_crin_presets():
    """Preset compositions for standard CRIN direct injector materials."""
    return [
        {
            "id": "crin_magnet_sleeve",
            "name": "Magnet Sleeve (16MnCrS5)",
            "family_id": "MAGNET_SLEEVE",
            "grade": "16MnCrS5",
            "composition": {
                "Fe": 93.5, "Cr": 1.08, "Mn": 0.88, "Mo": 0.22, "Si": 0.38, "S": 0.04, "C": 4.41, "O": 1.24
            }
        },
        {
            "id": "crin_dgv_bushing",
            "name": "DGV Bushing (ETG 100)",
            "family_id": "DGV_BUSHING",
            "grade": "ETG 100",
            "composition": {
                "Fe": 88.5, "Mn": 1.45, "Si": 0.25, "C": 3.5, "O": 1.2
            }
        },
        {
            "id": "crin_valve_piece",
            "name": "Valve Piece (100Cr6)",
            "family_id": "VALVE_PIECE",
            "grade": "100Cr6",
            "composition": {
                "Fe": 97.2, "Cr": 1.42, "Mn": 0.32, "Si": 0.28, "C": 0.95
            }
        },
        {
            "id": "crin_nozzle_needle",
            "name": "Nozzle Needle (S6-5-2 M2 HSS)",
            "family_id": "NOZZLE_NEEDLE",
            "grade": "S6-5-2",
            "composition": {
                "Fe": 82.5, "W": 4.65, "Mo": 4.20, "V": 1.45, "Cr": 4.10, "C": 0.85
            }
        },
        {
            "id": "crin_injector_body",
            "name": "Injector Body (42CrMo4)",
            "family_id": "INJECTOR_BODY",
            "grade": "42CrMo4",
            "composition": {
                "Fe": 96.2, "Cr": 1.10, "Mo": 0.22, "Mn": 0.75, "Si": 0.30
            }
        },
        {
            "id": "crin_o_ring",
            "name": "O-Ring (FPM Rubber)",
            "family_id": "O_RING",
            "grade": "FPM (N28GW13)",
            "composition": {
                "C": 58.2, "O": 18.5, "F": 20.1, "Fe": 1.2
            }
        }
    ]


def crin_dashboard_view(request: HttpRequest) -> HttpResponse:
    """CRIN workspace executive dashboard mirroring CRI dashboard layout exactly."""
    kb = load_crin_components()
    components = kb.get("components", {})
    nap_kb = load_crin_nap_stations()
    stations = nap_kb.get("stations", [])

    try:
        raw_analyses = list(CRINAnalysisHistory.objects.using("crin").all()[:10])
        total_count = CRINAnalysisHistory.objects.using("crin").count()
    except Exception:
        raw_analyses = []
        total_count = 0

    recent_analyses = []
    for item in raw_analyses:
        recent_analyses.append({
            'id': item.id,
            'timestamp': item.timestamp,
            'source_type': item.source_type,
            'filename': item.filename,
            'material_family': item.primary_component or 'Unknown',
            'top_component_name': item.primary_component or 'Unknown',
            'top_indirect_source_name': item.probable_nap_source or 'General NaP Area',
            'decision': item.decision.lower(),
            'compatibility_pct': item.compatibility_pct,
        })

    context = {
        "current_module": "crin",
        "current_section": "dashboard",
        "recent_analyses": recent_analyses,
        "total_analyses": total_count,
        # UI-6: computed from the knowledge files (were hard-coded 13 and 858)
        "families_count": len(load_crin_material_families().get("families", {})),
        "components_count": len(components),
        "nap_stations_count": len(stations),
        "total_reference_spectra": sum(int(c.get("sample_count") or 0) for c in components.values()),
    }
    return render(request, "crin/dashboard.html", context)


def crin_analyzer_view(request: HttpRequest) -> HttpResponse:
    """CRIN analyzer interface mirroring CRI analyzer screen exactly."""
    kb = load_crin_components()
    components_raw = list(kb.get("components", {}).values())
    dataset_elements = get_dataset_supported_elements()
    presets = get_crin_presets()

    families = []
    for c in components_raw:
        families.append({
            'family_id': c['component_id'],
            'label': c['display_name'],
            'grade_hint': c.get('material_grade', ''),
            'sample_count': c.get('sample_count', 0),
            'fingerprint_quality': c.get('fingerprint_quality', 'HIGH'),
            'discriminator_elements': c.get('discriminator_elements', []),
        })

    context = {
        "current_module": "crin",
        "current_section": "analyzer",
        "families": families,
        "active_family": families[0] if families else None,
        "presets": presets,
        "presets_json": json.dumps(presets),
        "dataset_elements": dataset_elements,
        "dataset_elements_json": json.dumps(dataset_elements),
    }
    return render(request, "crin/analyzer.html", context)


def crin_results_view(request: HttpRequest) -> HttpResponse:
    """Display results of a completed CRIN analysis mirroring CRI results page."""
    dataset_elements = get_dataset_supported_elements()
    rec_id = request.GET.get("id")
    initial_prediction = None
    
    if rec_id:
        try:
            rec = CRINAnalysisHistory.objects.using("crin").get(id=rec_id)
            initial_prediction = rec.get_full_result()
        except CRINAnalysisHistory.DoesNotExist:
            pass

    context = {
        "current_module": "crin",
        "current_section": "analyzer",
        "dataset_elements_json": json.dumps(dataset_elements),
        "initial_prediction_json": json.dumps(initial_prediction),
        "force_server_prediction": "true" if initial_prediction else "false",
    }
    return render(request, "crin/results.html", context)


from crin_engine.reference_loader import (
    load_crin_components,
    load_crin_material_families,
    load_crin_nap_stations,
    load_crin_aliases,
    save_crin_component_customization,
)
from services.crin.engine import predict_single_crin_spectrum_full


def _reconstruct_full_result_from_crin_history(rec) -> dict:
    """Return stored full_result_json if present, or reconstruct a complete result payload from legacy columns."""
    full = rec.get_full_result()
    if isinstance(full, dict) and isinstance(full.get('perSpectrum'), list) and len(full['perSpectrum']) > 0:
        full.setdefault('analysisId', rec.id)
        full.setdefault('timestamp', rec.timestamp)
        full.setdefault('sourceFilename', rec.filename or rec.source_type or 'CRIN Investigation Report')
        return full

    comp = rec.get_composition() or {}
    # UI-4: the old call passed keyword arguments this function does not have
    # (spec_meta, particle_location, injector_model, case_ref, fallback_elements);
    # the TypeError was swallowed and legacy rows vanished from the history page.
    spec_res = predict_single_crin_spectrum_full(
        spec=comp,
        spec_index=1,
        meta={'label': 'Spectrum 1', 'site_name': rec.particle_location or 'Site 1', 'page': 1},
        location_hint=rec.particle_location or '',
    )
    return {
        'analysisId': rec.id,
        'timestamp': rec.timestamp,
        'status': (rec.decision or spec_res.get('decision', 'unknown')).lower(),
        'decision': (rec.decision or spec_res.get('decision', 'unknown')).lower(),
        'materialFamily': rec.primary_component or spec_res.get('family', 'CRIN Direct Component'),
        'family': rec.primary_component or spec_res.get('family', 'CRIN Direct Component'),
        'familyCode': spec_res.get('familyCode', 'CRIN'),
        'gradeHint': rec.material_grade or spec_res.get('gradeHint', ''),
        'compatibility': rec.compatibility or spec_res.get('compatibility', 0.0),
        'compatibilityPct': rec.compatibility_pct or spec_res.get('compatibilityPct', 0),
        'processingTime': f"{(rec.processing_time_s or 0.02):.2f}s",
        'isPooled': False,
        'spectraCount': 1,
        'allSpectra': [comp],
        'perSpectrum': [spec_res],
        'pooledAverage': comp,
        'topCandidate': (spec_res.get('candidateComponents') or [None])[0],
        'candidateComponents': spec_res.get('candidateComponents') or [],
        'extractedComposition': comp,
        'indirectSourcePrediction': spec_res.get('indirectSourcePrediction'),
        'sourceFilename': rec.filename or rec.source_type or 'CRIN Investigation Report',
        'reportMetadata': {
            'case_reference': rec.case_reference or '',
            'injector_model': rec.injector_model or '',
            'particle_location': rec.particle_location or '',
        },
    }


def crin_history_view(request: HttpRequest) -> HttpResponse:
    """Dedicated CRIN analysis history mirroring CRI history page exactly with 3 tabs and dynamic results inspector."""
    try:
        analyses = list(CRINAnalysisHistory.objects.using("crin").all()[:100])
    except Exception:
        analyses = []

    try:
        audit_logs = list(CRINAuditLog.objects.using("crin").all()[:200])
    except Exception:
        audit_logs = []

    history_payloads = []
    for rec in analyses:
        try:
            payload = _reconstruct_full_result_from_crin_history(rec)
        except Exception as err:  # log and keep the record listed
            logger.warning("CRIN history record %s could not be reconstructed: %s", rec.id, err)
            payload = {
                'analysisId': rec.id, 'timestamp': rec.timestamp,
                'decision': (rec.decision or 'unknown').lower(), 'status': (rec.decision or 'unknown').lower(),
                'materialFamily': rec.material_body or 'not available', 'familyCode': 'CRIN',
                'primary_component': rec.primary_component or 'not available',
                'perSpectrum': [], 'allSpectra': [rec.get_composition()], 'candidateComponents': rec.get_candidates(),
                'sourceFilename': rec.filename or 'CRIN Investigation Report',
                'reconstructionError': str(err)[:200],
            }
        history_payloads.append(payload)

    selected_id = request.GET.get('id') or (history_payloads[0]['analysisId'] if history_payloads else None)
    selected_payload = None
    for p in history_payloads:
        if p.get('analysisId') == selected_id:
            selected_payload = p
            break
    if not selected_payload and history_payloads:
        selected_payload = history_payloads[0]

    dataset_elements = get_dataset_supported_elements()
    logs_frontend = [{
        'id': l.id,
        'timestamp': l.timestamp,
        'user': l.user_name,
        'userRole': l.user_role,
        'action': l.action,
        'actionType': l.action_type,
        'familyCode': l.entity_id or 'CRIN',
        'impactType': l.impact_type,
    } for l in audit_logs]

    feedback_records = []
    for l in audit_logs:
        if l.action_type == "feedback_correction":
            d = l.get_details()
            feedback_records.append({
                'id': l.id,
                'timestamp': l.timestamp,
                'analyst_name': l.user_name,
                'predicted_family': d.get('predicted_family', 'CRIN Component'),
                'predicted_component': d.get('predicted_component'),
                'confirmed_family': d.get('confirmed_family', 'CRIN Target'),
                'confirmed_component': d.get('confirmed_component'),
                'status': 'confirmed' if d.get('status') == 'confirmed' else 'corrected',
                'notes': d.get('notes') or l.action,
            })

    context = {
        'current_module': 'crin',
        'current_section': 'history',
        'history_records': analyses,
        'history_payloads_json': json.dumps(history_payloads),
        'selected_prediction_json': json.dumps(selected_payload) if selected_payload else 'null',
        'selected_history_id': selected_id or '',
        'dataset_elements': dataset_elements,
        'dataset_elements_json': json.dumps(dataset_elements),
        'feedback_records': feedback_records,
        'logs': logs_frontend,
        'top_tab': 'archive',
    }
    return render(request, 'crin/history.html', context)


@ensure_csrf_cookie
def crin_knowledge_view(request: HttpRequest) -> HttpResponse:
    """Dedicated CRIN Knowledge Base explorer mirroring CRI knowledge base page with 5 tabs and customization workbench."""
    fam_kb = load_crin_material_families()
    raw_families = fam_kb.get("families", {})
    kb = load_crin_components()
    raw_components = kb.get("components", {})
    nap_kb = load_crin_nap_stations()
    stations = nap_kb.get("stations", [])
    alias_data = load_crin_aliases()
    raw_aliases = alias_data.get("aliases", {})

    # 1. Map Material Families (13 Families: CRIN-F1a through CRIN-F11)
    families_list = []
    for fid, fdef in raw_families.items():
        comp_ids = fdef.get("components", [])
        comp_names = [raw_components.get(cid, {}).get('display_name', cid) for cid in comp_ids]
        fam_spectra = sum(raw_components.get(cid, {}).get('sample_count', 0) for cid in comp_ids)

        element_bands = []
        for el_sym, bdata in fdef.get('element_bands', {}).items():
            is_req = bdata.get('required', False)
            is_disc = el_sym in fdef.get('discriminators', [])
            mean_val = bdata.get('mean', (bdata.get('min', 0) + bdata.get('max', 0)) / 2.0)
            element_bands.append({
                'element': el_sym,
                'role': 'Required' if is_req else ('Discriminator' if is_disc else 'Allowed'),
                'isDiscriminator': is_disc,
                'min_wt_pct': bdata.get('min', 0.0),
                'max_wt_pct': bdata.get('max', 0.0),
                'mean_wt_pct': round(mean_val, 2),
                'barWidthPct': min(100, max(5, int(mean_val))),
            })

        families_list.append({
            'code': fid,
            'family_id': fid,
            'name': fdef.get('label', fid),
            'label': fdef.get('label', fid),
            'gradeHint': fdef.get('grade_hint', ''),
            'grade_hint': fdef.get('grade_hint', ''),
            'status': 'FIRM' if fid not in ('CRIN-F11',) else 'PROV',
            'nSpectra': fam_spectra,
            'sample_count': fam_spectra,
            'description': fdef.get('note', ''),
            'note': fdef.get('note', ''),
            'discriminators': fdef.get('discriminators', []),
            'foreign_elements': fdef.get('foreign_elements', []),
            'components': comp_names,
            'component_ids': comp_ids,
            'elementBands': element_bands,
            'ratioGates': fdef.get('ratios', []),
        })

    from django.urls import reverse
    from services.knowledge.family_view import annotate_families
    from services.rules.labels import apply_labels
    families_list = apply_labels('crin', annotate_families(families_list, 'crin', reverse('crin:rule_settings')))
    selected_fid = request.GET.get('fam') or 'CRIN-F4'
    active_family = None
    for f in families_list:
        if f['code'] == selected_fid:
            active_family = f
            break
    if not active_family and families_list:
        active_family = families_list[0]

    # 2. Map Components with elemental statistics for table and details display
    components_list = []
    for cid, c in sorted(raw_components.items(), key=lambda x: x[1].get('display_name', '')):
        elems = c.get("elements", {})
        fe_stat = elems.get("Fe", {})
        cr_stat = elems.get("Cr", {})
        mn_stat = elems.get("Mn", {})
        mo_stat = elems.get("Mo", {})
        s_stat = elems.get("S", {})
        ni_stat = elems.get("Ni", {})
        si_stat = elems.get("Si", {})
        w_stat = elems.get("W", {})

        element_bands = []
        for el_sym, el_data in elems.items():
            role_str = el_data.get("role", "common").title()
            is_disc = el_sym in c.get("discriminator_elements", [])
            med_val = el_data.get("median", 0.0)
            if med_val > 0.01 or is_disc or el_data.get("role") == "expected":
                element_bands.append({
                    'element': el_sym,
                    'role': 'Required' if is_disc or el_data.get("role") == "expected" else role_str,
                    'isDiscriminator': is_disc,
                    'min_wt_pct': el_data.get("min", 0.0),
                    'max_wt_pct': el_data.get("max", 0.0),
                    'mean_wt_pct': el_data.get("mean", med_val),
                    'median': med_val,
                    'q1': el_data.get("q1", 0.0),
                    'q3': el_data.get("q3", 0.0),
                    'iqr': el_data.get("iqr", 0.0),
                    'barWidthPct': min(100, max(5, int(med_val))),
                })

        comp_aliases = [k for k, v in raw_aliases.items() if v == cid and k != c.get('display_name')]
        sc = c.get('sample_count', 0)
        quality = c.get('fingerprint_quality', 'LOW')

        components_list.append({
            'component_id': cid,
            'code': cid,
            'display_name': c.get('display_name', cid),
            'name': c.get('display_name', cid),
            'raw_name': c.get('raw_name', cid),
            'material_body': c.get('material_body', 'Standard Alloy'),
            'material_grade': c.get('material_grade', 'Standard Alloy'),
            'gradeHint': c.get('material_grade', 'Standard Alloy'),
            'family_class': c.get('family_class', 'Cr-Mn Steel'),
            'family_id': c.get('family_id', 'CRIN-F4'),
            'sample_count': sc,
            'nSpectra': sc,
            'fingerprint_quality': quality,
            'data_sufficient': sc >= 5,
            'status': 'FIRM' if sc >= 5 else ('PROV' if sc > 0 else 'NO DATA'),
            'discriminator_elements': c.get('discriminator_elements', []),
            'discriminators': c.get('discriminator_elements', []),
            'critical_notes': c.get('critical_notes', ''),
            'description': c.get('critical_notes') or f"{c.get('display_name')} direct common rail injector component manufactured from {c.get('material_grade')}.",
            'fe_median': fe_stat.get('median', 0.0),
            'cr_median': cr_stat.get('median', 0.0),
            'mn_median': mn_stat.get('median', 0.0),
            'mo_median': mo_stat.get('median', 0.0),
            's_median': s_stat.get('median', 0.0),
            'ni_median': ni_stat.get('median', 0.0),
            'si_median': si_stat.get('median', 0.0),
            'w_median': w_stat.get('median', 0.0),
            'aliases': ', '.join(comp_aliases[:3]) if comp_aliases else 'Standard name',
            'elementBands': element_bands,
            'elements': elems,
            'components': [c.get('display_name', cid)],
        })

    components_list = apply_labels('crin', components_list)
    selected_cid = request.GET.get('comp') or (components_list[0]['component_id'] if components_list else None)
    active_component = None
    for item in components_list:
        if item['component_id'] == selected_cid:
            active_component = item
            break
    if not active_component and components_list:
        active_component = components_list[0]

    aliases_list = []
    for text_alias, target_cid in sorted(raw_aliases.items()):
        target_name = apply_labels('crin', raw_components.get(target_cid, {}).get('display_name', target_cid))
        aliases_list.append({
            'alias': text_alias,
            'canonical_id': target_cid,
            'target_name': target_name,
        })

    crin_rules = [
        {
            'name': '16MnCrS5 Location Gate',
            'target': 'Magnet Sleeve vs Armature Plate',
            'formula': 'Particle Location Context',
            'min': 0.0,
            'max': 1.0,
            'rationale': 'Magnet Sleeve occurs at Small O Ring / NB Seat; Armature Plate occurs at Z-Hole. Both share 16MnCrS5 (Fe~97.4%, Cr~1.1%, Mn~0.85%).',
            'severity': 'Critical',
        },
        {
            'name': 'Austenitic Stainless Cr/Ni Ratio',
            'target': 'INP (Cr-Ni Stainless Steel)',
            'formula': 'Cr / Ni >= 1.5 and Cr >= 16%',
            'min': 1.5,
            'max': 2.5,
            'rationale': 'Distinguishes Austenitic Stainless 1.4301 / SS 304 from High Speed Steels or Tool Steels.',
            'severity': 'Firm',
        },
        {
            'name': 'Bearing Steel Cr Threshold',
            'target': 'Control Valve / Ball (100Cr6)',
            'formula': 'Cr >= 1.35% and Cr <= 1.65%',
            'min': 1.35,
            'max': 1.65,
            'rationale': 'Identifies 100Cr6 bearing steel grade. Distinct from low alloy structural steels.',
            'severity': 'Firm',
        },
        {
            'name': 'High Speed Steel W/Mo Ratio',
            'target': 'Nozzle Needle (S 6-5-2 / HSS)',
            'formula': 'W >= 5.0% and Mo >= 4.5%',
            'min': 0.9,
            'max': 1.4,
            'rationale': 'Identifies Tungsten-Molybdenum High Speed Tool Steel used in wear-critical injector needles.',
            'severity': 'Firm',
        },
        {
            'name': 'Non-Metallic Exclusion Gate',
            'target': 'Organic / Non-Metallic Contamination',
            'formula': 'Sum of Alloy Elements (Fe+Cr+Mn+Ni...) < 10 wt%',
            'min': 0.0,
            'max': 10.0,
            'rationale': 'Excludes O-ring rubbers, seal elastomers, and cleaning solvent residues from alloy classification.',
            'severity': 'Gate',
        },
    ]

    dataset_elements = get_dataset_supported_elements()
    all_gates = [{'family_code': f['code'], 'family_name': f['name'], **g}
                 for f in families_list for g in f.get('ratioGates', [])]
    context = {
        'current_module': 'crin',
        'current_section': 'knowledge',
        'workspace': 'crin',
        'rules_api_url': reverse('crin_api:api_crin_rules_settings'),
        'kb_eyebrow': 'Engineering Reference Library \u2022 CRIN Injector & NaP Stations',
        'kb_title': 'Material, Injector Component & NaP Station Knowledge Base',
        'kb_intro': (f"Inspect and customize Direct Material Families ({len(families_list)}), Injector Components "
                     f"({len(components_list)}), NaP Assembly Stations ({len(stations)}), Reference Spectra (858), "
                     f"Component Aliases ({len(aliases_list)}), and Stoichiometric Gates."),
        'kb_tabs': [
            {'id': 'families', 'label': 'Material Families', 'count': len(families_list)},
            {'id': 'components', 'label': 'Injector Components', 'count': len(components_list)},
            {'id': 'stations', 'label': 'NaP Stations KB', 'count': len(stations)},
            {'id': 'spectra', 'label': 'Reference Spectra', 'count': 858},
            {'id': 'aliases', 'label': 'Component Aliases', 'count': len(aliases_list)},
            {'id': 'gates', 'label': 'Ratio Gates', 'count': len(all_gates)},
            {'id': 'rules', 'label': 'Prediction Rules', 'count': None},
        ],
        'kb_search_placeholder': ('Search across material families (Bearing Steel, 16MnCr5, HSS), injector components '
                                  '(Magnet Sleeve, Armature Plate, INP), NaP stations (Station 111, Station 10), and elemental bands...'),
        'families': families_list,
        'active_family': active_family,
        'families_json': json.dumps(families_list),
        'active_family_json': json.dumps(active_family) if active_family else 'null',
        'components': components_list,
        'active_component': active_component,
        'components_json': json.dumps(components_list),
        'active_component_json': json.dumps(active_component) if active_component else 'null',
        'stations': stations,
        'stations_json': json.dumps(stations),
        'aliases': aliases_list,
        'aliases_json': json.dumps(aliases_list),
        'crin_rules': crin_rules,
        'all_gates': all_gates,
        'dataset_elements': dataset_elements,
        'total_reference_spectra': 858,
    }
    return render(request, 'crin/knowledge.html', context)


def crin_reports_view(request: HttpRequest) -> HttpResponse:
    """CRIN reports view."""
    try:
        analyses = list(CRINAnalysisHistory.objects.using("crin").all())
    except Exception:
        analyses = []

    context = {
        "current_module": "crin",
        "current_section": "reports",
        "analyses": analyses,
    }
    return render(request, "crin/reports.html", context)


def crin_settings_view(request: HttpRequest) -> HttpResponse:
    """CRIN module settings (same layout as the CRI settings page)."""
    from services import settings_view as SV
    rs = SV.rule_summary("crin")
    try:
        n_fam = len(load_crin_material_families().get("families", {}))
        n_comp = len(load_crin_components().get("components", {}))
        n_st = len(load_crin_nap_stations().get("stations", []))
    except Exception:
        n_fam = n_comp = n_st = 0
    context = {
        "current_module": "crin",
        "current_section": "settings",
        **SV.settings_context("crin", [
            {"label": "Active rule set", "value": f"Version {rs['version']}", "sub": f"{rs['name']} \u00b7 {rs['engine']}"},
            {"label": "Injector components", "value": f"{n_comp} components", "sub": "858 reference spectra", "accent": True},
            {"label": "Material families", "value": f"{n_fam} families", "sub": f"{n_st} NaP stations"},
            {"label": "Database", "value": "crin_lab.db", "sub": "Independent SQLite database, active"},
        ], [{"id": "system", "label": "System & Engine"}]),
    }
    return render(request, "crin/settings.html", context)

