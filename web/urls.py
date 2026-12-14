from django.conf.urls import handler404
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LogoutView
from django.shortcuts import redirect
from django.urls import path
from django.contrib import admin


from . import views
from .certificate_payments import razorpay_webhook
from .views import (AddCentreUserAdminView, logout_view,
                    AddDownloadFormView, AddEmployeeView, AddHeadOfficeView,
                    AddKeralaSubCentreView, AddOnlineClassView,
                    AddSoftwareView, AddStateAdminView, AddStateCreateView,
                    AddStateDeleteView, AddStateListView, AddStateUpdateView,
                    AdminCenterUserDetailView, AdminCentreUserDeleteView,
                    AdminCentreUserListView, CentreUserListPDFView,
                    AdminDashboardView,
                    BannerCreateView, BannerDeleteView, BannerListView,
                    BannerToggleView, BannerUpdateView,
                    AdminKeralaSubCentreView, AdminStateListView,
                    AllKeralaService, AllSectionView, CareerAddAdminView,
                    CareerAdminListView, CareerApplicationsList,
                    CareerCreateView, CareerListView, CenterAddWalletView,
                    CenterWalletHistoryView, CenterWalletView,
                    CentreCertificateView, CentreNonActiveListView,
                    CentreSoftwareListView, CentreWalletTransListView,
                    
                     ContactListView,
                     CustomPasswordChangeView,
                    CustomPasswordResetCompleteView,
                    CustomPasswordResetConfirmView,
                    CustomPasswordResetDoneView, CustomPasswordResetView,
                     DeleteCareerApplicationsView,
                    DeleteCareerView,
                    DeleteContactView,
                    DeleteDownloadFormView, DeleteEmployeeView,
                    DeleteHeadOfficeView,
                    DeleteLatestNewsCentreView, DeleteMediaView,
                    DeleteOnlineClassView, DeleteStateView, DepartmentListView,
                    DistrictDashboardView, DistrictProfileView,
                    DownloadFileView, DownloadFormAdminListView,
                    DownloadFormListView, 
                    EditCentreUserView,
                    EditDownloadFormView, EditEmployeeView,
                    EditHeadOfficeView,EditLatestNewsCentreView, EditMediaView,
                    EditOnlineClassView,
                    EditStateView, EmployeeDetailView, EmployeeListView,
                    ErrorView, HeadofficeDashboardView,
                    HeadofficeListView,
                    KeralaStateEdistrictServiceView, KeralaStateWalletView,
                    KeralaSubCentreView, LatestNewsCentreAddView,
                    LatestNewsCentreListView,
                    MediaAdminCreateView, MediaAdminListView, MediaListView,
                    OnlineClassListView, OnlineClassView, OnlineClassVideoView,
                    FranchiseLatestNewsView, FranchiseLatestNewsThumbView,
                    MyStateServicesView,
                    SoftwaresView, SoftwareView,
                    StateDashboardView, StateDetailView, StateListView,
                    StateServiceByStateView, StateServiceCreateView,
                    StateServiceDeleteView, ServiceListExcelExportView,
                    StateServiceListView, ServiceListPDFExportView,
                    StateServiceUpdateView, StateServiceDetailsAPIView, csp_violation_report,csp_report_endpoint,
                    csp_report_view,AccountMasterView,AccountmMasterUserView,DeleteAccountmMasterUserView,
		    AccountMasterDetailView,EditAccountmMasterUserView,CompanyDetailsMasterView,CompanyMasterUserView,CompanyMasterDetailView,
		    DeletecompanymMasterUserView,EditCompanyMasterUserView,AccountDebitNoteView,DeleteDebitNoteView,SearchDebitTableView,AccountDebitNoteView,
		    AccountDebitTableView,VoucherConfigurationTable,ValidateVoucherConfiguration,DeleteDebitNoteView,VoucherConfigurationListView,
		    AccountCreditNoteView,AccountCreditTableView,SearchCreditTableView,AccountCreditNoteView,DeleteCreditNoteView,EnterAmountView,
		    ReceiptDetailView,ReceiptDetailView,ReceiptListTable,SearchReceiptView,EditReceiptView,EditPaymentView,SearchPaymentView,PaymentEnterAmountView,
		    PaymentListTable,JournalEntryView,JournalEntryTable,SearchJournalEntryView,EditJournalEntry,DeleteJournalEntryView,ContraEntryView,SearchContraEntryView,
		    EditContraEntry,ContraEntryTable,DeleteContraEntryView,LedgerSearchView,LedgerView,CashBookSearchView,CashBookView,BankBookSearchView,BankBookView,
		    DayBookSearchView,DayBookView,TrialBalanceView,ProfitAndLossSearchView,ProfitAndLossView,BalanceSheetSearchView,BalanceSheetView,
                    notfound)


def redirect_to_home(request):
    return redirect("/")


app_name = "web"

from . import enquiry_views
from . import login_history_views
from . import whatsapp_views
urlpatterns = [
    # Main
    path("", views.index, name="index"),
    # Custom Login
    path("login/", views.login_view, name="login_view"),
    # path("career/", CustomLoginView.as_view(), name="career"),
    # Home
    path("contact/", views.contact, name="contact"),
    path("about/", views.about, name="about"),
    path("what-we-do/", views.whatwedo, name="whatwedo"),
    path("career/", CareerListView.as_view(), name="career"),
    path("media/", MediaListView.as_view(), name="media"),
    path("privacy-policy/", views.privacy_policy, name="privacy_policy"),
    path("Cancellation_Refund_Policy/", views.Cancellation_Refund_Policy, name="Cancellation_Refund_Policy"),

    path(
        "terms-and-conditions/", views.terms_and_conditions, name="terms_and_conditions"
    ),
    path("404-not-found/", notfound, name="not_found"),
    # Admin Dashboard
    path(
        "head-office/admin/dashboard/",
        AdminDashboardView.as_view(),
        name="admin_dashboard",
    ),
    # admin - headoffice
    path(
        "head-office/headoffice/add/",
        AddHeadOfficeView.as_view(),
        name="add_headoffice",
    ),
    path(
        "head-office/headoffice/list/",
        HeadofficeListView.as_view(),
        name="headoffice_list",
    ),
    path(
        "head-office/headoffice/edit/<int:pk>/",
        EditHeadOfficeView.as_view(),
        name="edit_headoffice",
    ),
    path(
        "head-office/headoffice/delete/<int:pk>/",
        DeleteHeadOfficeView.as_view(),
        name="delete_headoffice",
    ),
    # admin - state
    path(
        "head-office/state/list/", AdminStateListView.as_view(), name="admin_state_list"
    ),
    path("head-office/add-state", AddStateAdminView.as_view(), name="add_state_admin"),
    path(
        "head-office/delete/state/<int:pk>/",
        DeleteStateView.as_view(),
        name="delete_state",
    ),
    path(
        "head-office/edit/state/<int:pk>/", EditStateView.as_view(), name="edit_state"
    ),
    # admin - kerala centre
    path(
        "head-office/franchise/add/",
        AddCentreUserAdminView.as_view(),
        name="add_centre_admin",
    ),
    path(
        "head-office/franchise/list/",
        AdminCentreUserListView.as_view(),
        name="franchise_list",
    ),
    path(
        "head-office/franchise/list/download-pdf/",
        CentreUserListPDFView.as_view(),
        name="franchise_list_pdf",
    ),
    path(
        "head-office/franchise/profile/<int:pk>/edit/",
        EditCentreUserView.as_view(),
        name="admin_edit_centre",
    ),
    path(
        "head-office/franchise/delete/<int:pk>/",
        AdminCentreUserDeleteView.as_view(),
        name="admin_delete_centre",
    ),
    path(
        "head-office/franchise/profile/<int:pk>/",
        AdminCenterUserDetailView.as_view(),
        name="admin_centre_profile",
    ),
    path(
        "head-office/franchise/online-class/list/",
        OnlineClassListView.as_view(),
        name="onlineclass_list",
    ),
    path(
        "head-office/franchise/online-class/add/",
        AddOnlineClassView.as_view(),
        name="add_online_class",
    ),
    path(
        "head-office/franchise/online-class/edit/<int:pk>/",
        EditOnlineClassView.as_view(),
        name="edit_onlineclass",
    ),
    path(
        "head-office/franchise/online-class/delete/<int:pk>/",
        DeleteOnlineClassView.as_view(),
        name="delete_onlineclass",
    ),
    # admin - home - contact details
    path(
        "head-office/contact-details/list/",
        ContactListView.as_view(),
        name="contact_list",
    ),
    path(
        "head-office/contact-details/delete/<int:pk>/",
        DeleteContactView.as_view(),
        name="delete_contact",
    ),
    # admin - home - media
    path("head-office/media/add/", MediaAdminCreateView.as_view(), name="add_media"),
    path("head-office/media/list/", MediaAdminListView.as_view(), name="media_list"),
    path(
        "head-office/media/edit/<int:pk>/", EditMediaView.as_view(), name="edit_media"
    ),
    path(
        "head-office/media/delete/<int:pk>/",
        DeleteMediaView.as_view(),
        name="delete_media",
    ),
    # admin - home - banners
    path("head-office/banners/", BannerListView.as_view(), name="banner_list"),
    path("head-office/banners/add/", BannerCreateView.as_view(), name="add_banner"),
    path("head-office/banners/edit/<int:pk>/", BannerUpdateView.as_view(), name="edit_banner"),
    path("head-office/banners/delete/<int:pk>/", BannerDeleteView.as_view(), name="delete_banner"),
    path("head-office/banners/toggle/<int:pk>/", BannerToggleView.as_view(), name="toggle_banner"),
    # admin - home - career
    path("head-office/career/add/", CareerAddAdminView.as_view(), name="add_career"),
    path("head-office/career/list/", CareerAdminListView.as_view(), name="career_list"),
    path(
        "head-office/career/delete/<int:pk>/",
        DeleteCareerView.as_view(),
        name="delete_career",
    ),
    # admin - kerala centre - download form
    path(
        "head-office/kerala/download-forms/add/",
        AddDownloadFormView.as_view(),
        name="add_downloadform",
    ),
    path(
        "head-office/kerala/download-form/list/",
        DownloadFormAdminListView.as_view(),
        name="downloadform_list",
    ),
    path(
        "head-office/kerala/download-form/edit/<int:pk>/",
        EditDownloadFormView.as_view(),
        name="edit_downloadform",
    ),
    path(
        "head-office/kerala/download-form/delete/<int:pk>/",
        DeleteDownloadFormView.as_view(),
        name="delete_downloadform",
    ),
    path(
        "head-office/franchise/wallet/transactions/",
        CentreWalletTransListView.as_view(),
        name="centre_wallet_trans",
    ),
    path(
        "head-office/franchise/non-active-centre/",
        CentreNonActiveListView.as_view(),
        name="non_active_centre",
    ),
    path(
        "head-office/franchise/software-list/",
        CentreSoftwareListView.as_view(),
        name="software_list",
    ),
    path(
        "head-office/franchise/software-add/",
        AddSoftwareView.as_view(),
        name="software_add",
    ),
    # path(
    #     "head-office/exam-register/list/",
    #     ExamRegisterListView.as_view(),
    #     name="exam_register_list",
    # ),
    path(
        "headoffice/dashboard/",
        HeadofficeDashboardView.as_view(),
        name="headoffice_dashboard",
    ),
    path(
        "state-dashboard/franchise-wallet/",
        KeralaStateWalletView.as_view(),
        name="keralastate_wallet",
    ),
    path(
        "state-dashboard/franchise-service/edistrict/",
        KeralaStateEdistrictServiceView.as_view(),
        name="kerala_edistrict",
    ),
    # Center
    path("error/", ErrorView.as_view(), name="error"),
    # Login
    path("accounts/logout/", logout_view, name="logout_view"),
    path("maintenance/", views.maintenance, name="maintenance"),
    path("offline/", views.offline, name="offline"),
    path("centre-contact/", views.centre_contact, name="centre_contact"),
    path("career-role/", views.career_role, name="career_role"),
    path("exam/", views.exam, name="exam"),
    path("state-dashboard/", StateDashboardView.as_view(), name="state_dashboard"),
    path(
        "edit/franchise-state/<int:pk>/",
        EditHeadOfficeView.as_view(),
        name="edit_keraladistrict",
    ),
    path(
        "delete/franchise-state/<int:pk>/",
        DeleteHeadOfficeView.as_view(),
        name="delete_keraladistrict",
    ),
    path(
        "state-dashboard/state-service",
        AllKeralaService.as_view(),
        name="all_service_kerala",
    ),
    path(
        "head-office/sub-centre/",
        AdminKeralaSubCentreView.as_view(),
        name="admin_kerala_subcentre",
    ),
    path("login/", views.login, name="entrepreneur_login"),
    path("contact/", views.contact, name="entrepreneur_contact"),
    path("addstate/add/", AddStateCreateView.as_view(), name="addstate_add"),
    path("states/add/", AddStateListView.as_view(), name="addstate_list"),
    path(
        "addstate/update/<int:pk>/",
        AddStateUpdateView.as_view(),
        name="addstate_update",
    ),
    path(
        "state/delete/<int:pk>/", AddStateDeleteView.as_view(), name="addstate_delete"
    ),
    # URLs for StateService
    path(
        "admin-dashboard/franchise-service/list/",
        StateServiceListView.as_view(),
        name="stateservice_list",
    ),
    path(
        "admin-dashboard/franchise-service/update/<int:pk>/",
        StateServiceUpdateView.as_view(),
        name="stateservice_update",
    ),
path(
    "stateservice/delete/<int:pk>/",
    StateServiceDeleteView.as_view(),
    name="stateservice_delete",
),

    path("franchise-dashboard/all-states/", StateListView.as_view(), name="state_list"),
    path("franchise-dashboard/my-services/", MyStateServicesView.as_view(), name="my_state_services"),
    path(
        "franchise-dashboard/services/<slug:slug>/",
        StateDetailView.as_view(),
        name="state_detail",
    ),
    path("states/services/", AllSectionView.as_view(), name="all_sections"),
    path(
        "states/services/export/pdf/",
        ServiceListPDFExportView.as_view(),
        name="stateservice_export_pdf",
    ),
    path(
        "states/services/export/excel/",
        ServiceListExcelExportView.as_view(),
        name="stateservice_export_excel",
    ),
    path(
        "states/<slug:state_slug>/services/",
        StateServiceByStateView.as_view(),
        name="stateservice_by_state",
    ),
    path(
        "stateservice/<int:pk>/details/",
        StateServiceDetailsAPIView.as_view(),
        name="stateservice_details",
    ),
    path(
        "states/<slug:state_slug>/services/add/",
        StateServiceCreateView.as_view(),
        name="add_service_for_state",
    ),
    path("password_reset/", CustomPasswordResetView.as_view(), name="password_reset"),
    path(
        "password_reset/done/",
        CustomPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        CustomPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        CustomPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    # franchise Dashboard
    path(
        "franchise-dashboard/dashboard/",
        DistrictDashboardView.as_view(),
        name="centre_dashboard",
    ),
    # franchise - all states
    # franchise - state services
    path(
        "franchise-dashboard/services/<slug:slug>/",
        StateDetailView.as_view(),
        name="state_detail",
    ),
    # franchise - Wallet
    path("franchise-dashboard/wallet/", CenterWalletView.as_view(), name="wallet"),
    path(
        "franchise-dashboard/add-wallet/",
        CenterAddWalletView.as_view(),
        name="add_wallet",
    ),
    path(
        "franchise-dashboard/wallet/history/",
        CenterWalletHistoryView.as_view(),
        name="history",
    ),
    # franchise - download forms
    path(
        "franchise-dashboard/download-forms/",
        DownloadFormListView.as_view(),
        name="download_form_list",
    ),
    path(
        "franchise-dashboard/download-file/<int:pk>/",
        DownloadFileView.as_view(),
        name="download_file",
    ),
    # franchise - tools
    path("franchise-dashboard/tools/", SoftwareView.as_view(), name="tools"),
    # franchise - online class
    path(
        "franchise-dashboard/online-class/",
        OnlineClassView.as_view(),
        name="online_class",
    ),
    path(
        "franchise-dashboard/latest-news/",
        FranchiseLatestNewsView.as_view(),
        name="franchise_latest_news",
    ),
    path(
        "franchise-dashboard/latest-news/<int:pk>/thumb/",
        FranchiseLatestNewsThumbView.as_view(),
        name="franchise_latest_news_thumb",
    ),
    path(
        "online-class/video/<int:pk>/",
        OnlineClassVideoView.as_view(),
        name="online_class_video",
    ),
    # franchise - softwares
    path("franchise-dashboard/softwares/", SoftwaresView.as_view(), name="softwares"),
    # franchise - sub centre
    path(
        "franchise-dashboard/sub-centre/",
        KeralaSubCentreView.as_view(),
        name="kerala_subcentre",
    ),
    path(
        "franchise-dashboard/sub-centre/request/",
        AddKeralaSubCentreView.as_view(),
        name="add_kerala_subcentre",
    ),
    # franchise - profile
    path(
        "franchise-dashboard/profile/",
        DistrictProfileView.as_view(),
        name="keraladistrict_profile",
    ),
    path(
        "franchise-dashboard/profile/<int:profile_id>/change-password/",
        CustomPasswordChangeView.as_view(),
        name="change_password",
    ),
    ###################################### EMPLOYEE START ####################################################
    path(
        "head-office/department/", DepartmentListView.as_view(), name="department_list"
    ),
    path(
        "head-office/employee/list/", EmployeeListView.as_view(), name="employee_list"
    ),
    path("employee/add/", AddEmployeeView.as_view(), name="add_employee"),
    path("edit/employee/<int:pk>/", EditEmployeeView.as_view(), name="edit_employee"),
    path(
        "delete/employee/<int:pk>/",
        DeleteEmployeeView.as_view(),
        name="delete_employee",
    ),
    path(
        "employee/profile/<int:pk>/",
        EmployeeDetailView.as_view(),
        name="admin_employee_profile",
    ),
    ###################################### EMPLOYEE END ####################################################
    # Headoffice Dashboard
    path(
        "headoffice-dashboard/all-states/",
        AllSectionView.as_view(),
        name="headoffice_state_list",
    ),
    path("head-office/popular-services/", views.service_list, name="service_list"),
    path("career-form/", CareerCreateView.as_view(), name="career_form"),
    path(
        "career-applications/",
        CareerApplicationsList.as_view(),
        name="career_applications",
    ),
    path(
        "head-office/career/applications/delete/<int:pk>/",
        DeleteCareerApplicationsView.as_view(),
        name="delete_career_applications",
    ),
    path(
        "latest-news/centre/add/",
        LatestNewsCentreAddView.as_view(),
        name="latest_news_add",
    ),
    path(
        "latest-news/centre/list/",
        LatestNewsCentreListView.as_view(),
        name="latest_news_list",
    ),
    path(
        "latest-news/centre/delete/<int:pk>/",
        DeleteLatestNewsCentreView.as_view(),
        name="latest_news_delete",
    ),
    path(
        "latest-news/centre/edit/<int:pk>/",
        EditLatestNewsCentreView.as_view(),
        name="latest_news_edit",
    ),
    # Redirect any requests to /controlpanel/ to home page
    path("controlpanel/", redirect_to_home),
    # Handle URLs that start with /controlpanel/
    path("controlpanel/<path:path>/", redirect_to_home),
    path(
        "franchise-dashboard/download/certificate/",
        CentreCertificateView.as_view(),
        name="centre_certificate_download",
    ),
    path(
        "franchise-dashboard/certificate/",
        CentreCertificateView.as_view(),
        name="centre_certificate_view",
    ),
    path(
        "franchise-dashboard/certificate-payment/",
        views.centre_certificate_payment,
        name="centre_certificate_payment",
    ),
    path('csp-report-endpoint', views.csp_report_view, name='csp_report'),
    
    path('button', views.render_button, name='render_button'),





    path('csp-violation-report/', csp_violation_report, name='csp_violation_report'),
    path('csp-report-endpoint', csp_report_endpoint, name='csp_report_endpoint'),
    path('csp-report-endpoint', views.csp_report_view),

    path("csp-report-endpoint", csp_report_view, name="csp_report"),

    path("admin_complaints", views.admin_complaints, name="admin_complaints"),
    path("franchise-dashboard/centre_certificate/", views.centre_certificate, name="centre_certificate"),
    path("franchise-dashboard/tec_certificate/", views.tec_certificate, name="tec_certificate"),



    path("certificate_payment_order/", views.certificate_payment_order, name="certificate_payment_order"),
    path("payment_success/", views.payment_success, name="payment_success"),

    path("main_certificate/", views.main_certificate, name="main_certificate"),
    path("payments/razorpay/webhook/", razorpay_webhook, name="razorpay_webhook"),



    ###################################### ################ ####################################################
    ######################################  ACCOUNTS START  ####################################################
    ###################################### ################ ####################################################




    # accounts - account master
    path('account-master/', AccountMasterView.as_view(), name='acc_master'),
    path('account-master-list/',AccountmMasterUserView.as_view(),name='acc_master_list'),
    path('delete/account-master-list/<int:pk>/', DeleteAccountmMasterUserView.as_view(), name='delete_acc_master_list'),
    path('account/<slug:slug>/', AccountMasterDetailView.as_view(), name='account_master_detail'),
    path('edit/account-master-list/<slug:slug>/', EditAccountmMasterUserView.as_view(), name='edit_acc_master_list'),

    # accounts - company master
    path('accounts/company-master/details/', CompanyDetailsMasterView.as_view(), name='company_details_master'),
    path('accounts/company-master/list/',CompanyMasterUserView.as_view(),name='company_master_list'),
    path('accounts/company-master/<slug:slug>/', CompanyMasterDetailView.as_view(), name='companymaster_detail'),
    path("accounts/company-master/delete/<int:pk>/",DeletecompanymMasterUserView.as_view(),name="delete_company_master_list",),
    path("accounts/company-master/edit/<int:pk>/",EditCompanyMasterUserView.as_view(),name="edit_company_master_list"),



    # accounts - debit-note
    path("accounts/debit-note/",AccountDebitNoteView.as_view(),name="account_debit_note"),
    path('debit-note/delete/<int:pk1>/<int:pk2>/', DeleteDebitNoteView.as_view(), name='delete_debit_note'),
    path("accounts/debit-note/search/",SearchDebitTableView.as_view(),name="search_debit_note"),
    path("accounts/debit-note/<str:series>/<int:serial_no>/", AccountDebitNoteView.as_view(), name="account_debit_note"),
    path("accounts/debit-note/table/",AccountDebitTableView.as_view(),name="account_debit_table"),

    # accounts - voucher configuration 
    path('accounts/voucher-configuration/list/search/', VoucherConfigurationTable.as_view(), name='voucher_search'),
    path('accounts/voucher-configuration/', VoucherConfigurationListView.as_view(), name='voucher_configuration'),
    path('accounts/voucher-configuration/validate/', ValidateVoucherConfiguration.as_view(), name='validate_voucher_configuration'),


    # accounts - credit-note
    path("accounts/credit-note/",AccountCreditNoteView.as_view(),name="account_credit_note"),
    path("accounts/credit-note/table/",AccountCreditTableView.as_view(),name="account_credit_table"),
    path("accounts/credit-note/search/",SearchCreditTableView.as_view(),name="search_credit_note"),
    path('accounts/credit-note/<str:series>/<str:serial_no>/', AccountCreditNoteView.as_view(), name='account_credit_note'),
    path('accounts/credit-note/delete/<int:pk1>/<int:pk2>/', DeleteCreditNoteView.as_view(), name='delete_credit_note'),


    # accounts - receipt voucher
    path('accounts/receipt-voucher/', EnterAmountView.as_view(), name='receipt'),
    path('accounts/receipt-voucher/<int:voucher_id>/', ReceiptDetailView.as_view(), name='receipt_detail'),
    path('accounts/receipt-voucher/<int:voucher_id>/', ReceiptDetailView.as_view(), name='receipt_detail'),
    path("accounts/receipt-voucher/list/", ReceiptListTable.as_view(), name="receipt_list"),
    path('accounts/receipt-voucher-modify/', SearchReceiptView.as_view(), name='receipt_modify'),
    path('accounts/receipt-voucher/edit/', EditReceiptView.as_view(), name='edit_receipt'),

    # accounts - payment voucher
    path('accounts/payment-voucher/edit/', EditPaymentView.as_view(), name='edit_payment'),
    path('accounts/payment-voucher-modify/', SearchPaymentView.as_view(), name='payment_modify'),
    path('accounts/payment-voucher/', PaymentEnterAmountView.as_view(), name='payment'),
    path("accounts/payment-voucher/list/", PaymentListTable.as_view(), name="payment_list"),


    # accounts - Journal entry
    path('accounts/journal-entry/', JournalEntryView.as_view(), name='account_journal_entry'),
    path("accounts/journal-entry/table/",JournalEntryTable.as_view(),name="account_journal_table"),
    path('accounts/journal-entry/search/', SearchJournalEntryView.as_view(), name='search_journal_entry'),
    path('accounts/journal-entry/edit/', EditJournalEntry.as_view(), name='edit_journal_entry'),
    path('accounts/journal-entry/delete/<str:voucher_no>/', DeleteJournalEntryView.as_view(), name='delete_journal_entry'),



    #accounts - Contra entry
    path('accounts/contra-entry/', ContraEntryView.as_view(), name='account_contra_entry'),
    path('accounts/contra-entry/search/', SearchContraEntryView.as_view(), name='search_contra_entry'),
    path('accounts/contra-entry/edit/', EditContraEntry.as_view(), name='edit_contra_entry'),
    path("accounts/contra-entry/table/",ContraEntryTable.as_view(),name="account_contra_table"),
    path('accounts/contra-entry/delete/<str:voucher_no>/', DeleteContraEntryView.as_view(), name='delete_contra_entry'),



    # accounts - ledger
    path("accounts/ledger/search/", LedgerSearchView.as_view(), name="ledger_search"),
    path("accounts/ledger/list/<str:account_code>/<str:start_date>/<str:end_date>/",LedgerView.as_view(),name="ledger",),

    # accounts - cashbook
    path("accounts/cashbook/search/", CashBookSearchView.as_view(), name="cashbook_search"),
    path("accounts/cashbook/list/<str:account_code>/<str:start_date>/<str:end_date>/",CashBookView.as_view(),name="cashbook",),


    # accounts - bankbook
    path("accounts/bank/search/", BankBookSearchView.as_view(), name="bankbook_search"),
    path("accounts/bank/list/<str:account_code>/<str:start_date>/<str:end_date>/",BankBookView.as_view(),name="bankbook",),

    # accounts - daybook
    path("accounts/daybook/search/", DayBookSearchView.as_view(), name="daybook_search"),
    path('accounts/daybook/list/<str:start_date>/<str:end_date>/', DayBookView.as_view(), name='daybook'),

    path('accounts/trial-balance', TrialBalanceView.as_view(), name='trial_balance'),

    # accounts - profit and loss
    path("accounts/profit-and-loss/search/", ProfitAndLossSearchView.as_view(), name="profit_and_loss_search"),
    path('accounts/profit-and-loss/list/<str:start_date>/<str:end_date>/', ProfitAndLossView.as_view(), name='profit_and_loss'),

    # accounts - balance sheet
    path("accounts/balance-sheet/search/", BalanceSheetSearchView.as_view(), name="balance_sheet_search"),
    path('accounts/balance-sheet/list/<str:start_date>/<str:end_date>/', BalanceSheetView.as_view(), name='balance_sheet'),

    ###################################### ACCOUNTS END ####################################################


    path("deposit-money/", views.deposit_money, name="deposit_money"),
    # path('diagnose-keys/', views.diagnose_keys, name='diagnose_keys'),
    # Enquiry & Customer Support
    path("franchise-dashboard/enquiries/", enquiry_views.EnquiryMyTicketsView.as_view(), name="enquiry_my_tickets"),
    path("franchise-dashboard/enquiries/new/", enquiry_views.EnquiryNewView.as_view(), name="enquiry_new"),
    path("franchise-dashboard/enquiries/<int:pk>/", enquiry_views.EnquiryThreadView.as_view(), name="enquiry_thread"),
    path("head-office/enquiries/", enquiry_views.EnquiryAdminListView.as_view(), name="enquiry_admin_list"),
    path("head-office/enquiries/settings/", enquiry_views.EnquirySettingsView.as_view(), name="enquiry_settings"),
    path("head-office/enquiries/<int:pk>/", enquiry_views.EnquiryAdminDetailView.as_view(), name="enquiry_admin_detail"),
    path("head-office/enquiries/<int:pk>/retry/<int:msg_id>/", enquiry_views.EnquiryRetryEmailView.as_view(), name="enquiry_retry_email"),
    # Centre login history
    path("head-office/centre-login-history/", login_history_views.LoginHistoryDashboardView.as_view(), name="login_history"),
    path("head-office/centre-login-history/failed/", login_history_views.LoginFailureListView.as_view(), name="login_history_failed"),
    path("head-office/centre-login-history/export/<str:kind>/<str:fmt>/", login_history_views.LoginHistoryExportView.as_view(), name="login_history_export"),
    path("head-office/centre-login-history/<int:pk>/", login_history_views.LoginHistoryDetailView.as_view(), name="login_history_detail"),
    # WhatsApp contact management
    path("head-office/whatsapp-contacts/", whatsapp_views.WhatsAppContactListView.as_view(), name="whatsapp_list"),
    path("head-office/whatsapp-contacts/add/", whatsapp_views.WhatsAppContactCreateView.as_view(), name="whatsapp_add"),
    path("head-office/whatsapp-contacts/<int:pk>/edit/", whatsapp_views.WhatsAppContactUpdateView.as_view(), name="whatsapp_edit"),
    path("head-office/whatsapp-contacts/<int:pk>/toggle/", whatsapp_views.WhatsAppContactToggleView.as_view(), name="whatsapp_toggle"),
    path("franchise-dashboard/whatsapp/contact/", whatsapp_views.WhatsAppResolveView.as_view(), name="whatsapp_resolve"),
]
handler404 = notfound





