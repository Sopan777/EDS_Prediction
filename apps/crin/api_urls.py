"""
apps/crin/api_urls.py
=====================
REST API URL routes under /api/crin/.
"""

from django.urls import path
from apps.crin.api_views import (
    CRINAnalyzeAPIView,
    CRINExtractAPIView,
    CRINHistoryAPIView,
    CRINComponentsAPIView,
    crin_health_api,
)

app_name = 'crin_api'

urlpatterns = [
    path('analyze', CRINAnalyzeAPIView.as_view(), name='api_crin_analyze'),
    path('extract', CRINExtractAPIView.as_view(), name='api_crin_extract'),
    path('history', CRINHistoryAPIView.as_view(), name='api_crin_history'),
    path('components', CRINComponentsAPIView.as_view(), name='api_crin_components'),
    path('health', crin_health_api, name='api_crin_health'),
]
