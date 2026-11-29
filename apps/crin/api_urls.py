"""
apps/crin/api_urls.py
=====================
REST API URL routes under /api/crin/.
"""

from django.urls import path
from apps.crin.api_views import (
    CRINAnalyzeAPIView,
    CRINExtractAPIView,
    CRINPredictSingleSpectrumAPIView,
    CRINHistoryAPIView,
    CRINComponentsAPIView,
    CRINMaterialFamiliesAPIView,
    CRINFeedbackAPIView,
    crin_health_api,
)
from apps.rules.views import RuleSettingsAPIView, batch_report_latest

app_name = 'crin_api'


def _rules(action):
    return RuleSettingsAPIView.as_view(workspace='crin', action=action)

urlpatterns = [
    path('analyze', CRINAnalyzeAPIView.as_view(), name='api_crin_analyze'),
    path('extract', CRINExtractAPIView.as_view(), name='api_crin_extract'),
    path('predict-spectrum', CRINPredictSingleSpectrumAPIView.as_view(), name='api_crin_predict_spectrum'),
    path('history', CRINHistoryAPIView.as_view(), name='api_crin_history'),
    path('families', CRINMaterialFamiliesAPIView.as_view(), name='api_crin_families'),
    path('families/<str:fid>', CRINMaterialFamiliesAPIView.as_view(), name='api_crin_families_detail'),
    path('components', CRINComponentsAPIView.as_view(), name='api_crin_components'),
    path('components/<str:cid>', CRINComponentsAPIView.as_view(), name='api_crin_components_detail'),
    path('feedback', CRINFeedbackAPIView.as_view(), name='api_crin_feedback'),
    path('health', crin_health_api, name='api_crin_health'),
    # Rule settings (design C.7); CSRF enforced
    path('batch-report/latest', batch_report_latest, name='api_crin_batch_report_latest'),
    path('rules/settings', _rules('settings'), name='api_crin_rules_settings'),
    path('rules/settings/validate', _rules('validate'), name='api_crin_rules_settings_validate'),
    path('rules/settings/reset', _rules('reset'), name='api_crin_rules_settings_reset'),
    path('rules/settings/versions', _rules('versions'), name='api_crin_rules_settings_versions'),
    path('rules/settings/versions/<int:version>/activate', _rules('activate'), name='api_crin_rules_settings_activate'),
]
