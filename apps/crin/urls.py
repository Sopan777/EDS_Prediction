"""
apps/crin/urls.py
=================
URL patterns for the CRIN fullstack workspace templates.
"""

from django.urls import path
from apps.crin.views import (
    crin_dashboard_view,
    crin_analyzer_view,
    crin_results_view,
    crin_history_view,
    crin_knowledge_view,
    crin_reports_view,
    crin_settings_view,
)
from apps.rules.views import rule_settings_page
from apps.analyzer.report_editor_views import report_editor_download, report_editor_page, report_editor_prefill

app_name = 'crin'

urlpatterns = [
    path('', crin_dashboard_view, name='dashboard'),
    path('dashboard/', crin_dashboard_view, name='dashboard_alias'),
    path('analyze/', crin_analyzer_view, name='analyzer'),
    path('results/', crin_results_view, name='results'),
    path('report-editor/', report_editor_page, {'workspace': 'crin'}, name='report_editor'),
    path('history/', crin_history_view, name='history'),
    path('knowledge/', crin_knowledge_view, name='knowledge'),
    path('reports/', crin_reports_view, name='reports'),
    path('settings/', crin_settings_view, name='settings'),
    path('settings/rules/', rule_settings_page, {'workspace': 'crin'}, name='rule_settings'),
]
