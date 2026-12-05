"""
config/urls.py
==============
Root URL configuration for Spectral Lab - MaterialID Django full-stack application.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.analyzer.views import (
    dashboard_view,
    analyzer_view,
    prediction_results_view,
    health_api,
    AnalyzeAPIView,
    PredictSingleSpectrumAPIView,
    IndirectSourcePredictAPIView,
    ExtractEDSFileAPIView,
    download_excel_template_api,
    PresetsAPIView,
    list_components_api,
    get_component_detail_api,
    validation_results_api,
    InternalSourcePredictV2APIView,
    DataReconciliationAPIView,
)
from apps.knowledge.views import (
    knowledge_view,
    gate_editor_view,
    list_families_api,
    get_family_detail_api,
    IndirectKBAPIView,
    GatesAPIView,
    ValidateGatesAPIView,
)
from apps.history.views import history_view, AuditLogsAPIView, AnalysisHistoryAPIView
from apps.users.views import users_view, UsersAPIView, UserDetailAPIView
from apps.reports.views import reports_view, ReportsAPIView
from apps.feedback.views import FeedbackAPIView
from apps.rules.views import RuleSettingsAPIView, batch_report_latest, batch_report_run, rule_settings_page
from apps.analyzer.report_editor_views import report_editor_download, report_editor_page, report_editor_prefill

from django.views.generic.base import RedirectView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('favicon.ico', RedirectView.as_view(url=settings.STATIC_URL + 'images/favicon.ico', permanent=True)),

    # Frontend Views (Full-Stack Django Templates)
    path('', dashboard_view, name='home'),
    path('dashboard/', dashboard_view, name='dashboard_page'),
    path('analyzer/', analyzer_view, name='analyzer_page'),
    path('analyzer/results/', prediction_results_view, name='analyzer_results_page'),
    path('analyzer/report-editor/', report_editor_page, {'workspace': 'cri'}, name='report_editor_page'),
    path('api/report-editor/prefill', report_editor_prefill, {'workspace': 'cri'}, name='api_report_editor_prefill'),
    path('api/report-editor/download', report_editor_download, {'workspace': 'cri'}, name='api_report_editor_download'),
    path('knowledge/', knowledge_view, name='knowledge_page'),
    # UI-7: this path was registered twice ('gate_editor' and 'gate_editor_page');
    # only 'gate_editor' is used by the templates.
    path('gates/<str:fid>/', gate_editor_view, name='gate_editor'),
    path('history/', history_view, name='history_page'),
    path('users/', users_view, name='users_page'),
    path('settings/', users_view, name='settings_page'),
    path('settings/rules/', rule_settings_page, {'workspace': 'cri'}, name='rule_settings_page'),
    path('reports/', reports_view, name='reports_page'),

    # REST / JSON APIs (Backwards compatible with React and Python clients)
    path('api/health', health_api, name='api_health'),
    path('api/analyze', AnalyzeAPIView.as_view(), name='api_analyze'),
    path('api/predict-spectrum', PredictSingleSpectrumAPIView.as_view(), name='api_predict_spectrum'),
    path('api/indirect-predict', IndirectSourcePredictAPIView.as_view(), name='api_indirect_predict'),
    path('api/extract', ExtractEDSFileAPIView.as_view(), name='api_extract'),
    path('api/template/excel', download_excel_template_api, name='api_template_excel'),
    path('api/presets', PresetsAPIView.as_view(), name='api_presets'),

    path('api/families', list_families_api, name='api_families'),
    path('api/families/<str:fid>', get_family_detail_api, name='api_family_detail'),
    path('api/indirect-kb', IndirectKBAPIView.as_view(), name='api_indirect_kb'),
    path('api/gates', GatesAPIView.as_view(), name='api_gates'),
    path('api/gates/validate', ValidateGatesAPIView.as_view(), name='api_gates_validate'),
    path('api/gates/<str:fid>', GatesAPIView.as_view(), name='api_gates_family'),

    path('api/audit-logs', AuditLogsAPIView.as_view(), name='api_audit_logs'),
    path('api/history', AnalysisHistoryAPIView.as_view(), name='api_history'),

    path('api/users', UsersAPIView.as_view(), name='api_users'),
    path('api/users/<str:uid>', UserDetailAPIView.as_view(), name='api_user_detail'),

    path('api/components', list_components_api, name='api_components'),
    path('api/components/<str:cid>', get_component_detail_api, name='api_component_detail'),
    path('api/validate', validation_results_api, name='api_validate'),
    path('api/v2/predict', InternalSourcePredictV2APIView.as_view(), name='api_v2_predict'),
    path('api/v2/reconciliation', DataReconciliationAPIView.as_view(), name='api_v2_reconciliation'),

    path('api/feedback', FeedbackAPIView.as_view(), name='api_feedback'),
    path('api/batch-report/latest', batch_report_latest, name='api_batch_report_latest'),
    path('api/batch-report/run', batch_report_run, name='api_batch_report_run'),

    # Rule settings; CSRF enforced
    path('api/rules/settings', RuleSettingsAPIView.as_view(workspace='cri', action='settings'), name='api_rules_settings'),
    path('api/rules/settings/validate', RuleSettingsAPIView.as_view(workspace='cri', action='validate'), name='api_rules_settings_validate'),
    path('api/rules/settings/reset', RuleSettingsAPIView.as_view(workspace='cri', action='reset'), name='api_rules_settings_reset'),
    path('api/rules/settings/versions', RuleSettingsAPIView.as_view(workspace='cri', action='versions'), name='api_rules_settings_versions'),
    path('api/rules/settings/versions/<int:version>/activate', RuleSettingsAPIView.as_view(workspace='cri', action='activate'), name='api_rules_settings_activate'),

    path('api/reports', ReportsAPIView.as_view(), name='api_reports'),
    
    # CRIN Workspace & REST APIs (Customer Rejection Investigation and Notification)
    path('crin/', include('apps.crin.urls', namespace='crin')),
    path('api/crin/', include('apps.crin.api_urls', namespace='crin_api')),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT or settings.STATICFILES_DIRS[0])
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
