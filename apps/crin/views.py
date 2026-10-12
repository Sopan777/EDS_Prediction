"""
apps/crin/views.py
==================
Full-stack Django template views for the CRIN workspace (Customer Rejection
Investigation and Notification) at NaP.
"""

import json
from django.shortcuts import render, redirect
from django.http import HttpRequest, HttpResponse, Http404

from apps.crin.models import CRINAnalysisHistory
from crin_engine.reference_loader import load_crin_components, load_crin_nap_stations
from services.eds.extractor import get_dataset_supported_elements

def crin_dashboard_view(request: HttpRequest) -> HttpResponse:
    """CRIN workspace executive dashboard showing statistics from crin_lab.db."""
    kb = load_crin_components()
    components = kb.get("components", {})
    nap_kb = load_crin_nap_stations()
    stations = nap_kb.get("stations", [])

    try:
        recent = list(CRINAnalysisHistory.objects.using("crin").all()[:10])
        total_count = CRINAnalysisHistory.objects.using("crin").count()
    except Exception:
        recent = []
        total_count = 0

    context = {
        "current_module": "crin",
        "current_section": "crin_dashboard",
        "recent_analyses": recent,
        "total_analyses": total_count,
        "components_count": len(components),
        "nap_stations_count": len(stations),
        "total_reference_spectra": kb.get("total_in_stats_spectra", 543),
    }
    return render(request, "crin/dashboard.html", context)


def crin_analyzer_view(request: HttpRequest) -> HttpResponse:
    """CRIN analyzer interface allowing EDS upload or manual entry with case context."""
    kb = load_crin_components()
    components = list(kb.get("components", {}).values())
    dataset_elements = get_dataset_supported_elements()

    context = {
        "current_module": "crin",
        "current_section": "crin_analyzer",
        "components": components,
        "dataset_elements": dataset_elements,
        "dataset_elements_json": json.dumps(dataset_elements),
    }
    return render(request, "crin/analyzer.html", context)


def crin_results_view(request: HttpRequest) -> HttpResponse:
    """Display results of a completed CRIN analysis."""
    rec_id = request.GET.get("id")
    result_data = None
    
    if rec_id:
        try:
            rec = CRINAnalysisHistory.objects.using("crin").get(id=rec_id)
            result_data = rec.get_full_result()
        except CRINAnalysisHistory.DoesNotExist:
            pass

    context = {
        "current_module": "crin",
        "current_section": "crin_analyzer",
        "result_data": result_data,
        "result_data_json": json.dumps(result_data) if result_data else "null",
    }
    return render(request, "crin/results.html", context)


def crin_history_view(request: HttpRequest) -> HttpResponse:
    """Dedicated CRIN analysis history retrieved exclusively from crin_lab.db."""
    try:
        analyses = list(CRINAnalysisHistory.objects.using("crin").all())
    except Exception:
        analyses = []

    context = {
        "current_module": "crin",
        "current_section": "crin_history",
        "analyses": analyses,
        "total_count": len(analyses),
    }
    return render(request, "crin/history.html", context)


def crin_knowledge_view(request: HttpRequest) -> HttpResponse:
    """Dedicated CRIN Knowledge Base explorer (Direct Injector Components and NaP Stations)."""
    kb = load_crin_components()
    components = list(kb.get("components", {}).values())
    nap_kb = load_crin_nap_stations()
    stations = nap_kb.get("stations", [])

    context = {
        "current_module": "crin",
        "current_section": "crin_knowledge",
        "components": components,
        "stations": stations,
        "components_json": json.dumps(components),
        "stations_json": json.dumps(stations),
    }
    return render(request, "crin/knowledge.html", context)


def crin_reports_view(request: HttpRequest) -> HttpResponse:
    """CRIN reports view."""
    try:
        analyses = list(CRINAnalysisHistory.objects.using("crin").all())
    except Exception:
        analyses = []

    context = {
        "current_module": "crin",
        "current_section": "crin_reports",
        "analyses": analyses,
    }
    return render(request, "crin/reports.html", context)


def crin_settings_view(request: HttpRequest) -> HttpResponse:
    """CRIN module settings."""
    context = {
        "current_module": "crin",
        "current_section": "crin_settings",
    }
    return render(request, "crin/settings.html", context)
