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

app_name = 'crin_api'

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
]
