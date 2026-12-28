// Generated from the inline handlers in index.html by tools/convert-inline-handlers.py.
// One delegated listener per event type; each action is a real function, so the
// page needs no inline script and no 'unsafe-inline' in script-src.
(function () {
  var ACTIONS = {};
  var ACTION_TYPES = {};
  ACTION_TYPES.a1 = 'click';
  ACTIONS.a1 = function (el, event) {
    toggleLandingMobileMenu()
  };
  ACTION_TYPES.a2 = 'click';
  ACTIONS.a2 = function (el, event) {
    window.__ready(function(){toggleThemeMode()}, this)
  };
  ACTION_TYPES.a3 = 'click';
  ACTIONS.a3 = function (el, event) {
    launchControlPlane()
  };
  ACTION_TYPES.a4 = 'click';
  ACTIONS.a4 = function (el, event) {
    window.__retryBundles()
  };
  ACTION_TYPES.a5 = 'click';
  ACTIONS.a5 = function (el, event) {
    window.__ready(function(){openNodeDeepDive('weibull_retries')}, this)
  };
  ACTION_TYPES.a6 = 'click';
  ACTIONS.a6 = function (el, event) {
    window.__ready(function(){openNodeDeepDive('npci_switch')}, this)
  };
  ACTION_TYPES.a7 = 'click';
  ACTIONS.a7 = function (el, event) {
    window.__ready(function(){openNodeDeepDive('redis_cas')}, this)
  };
  ACTION_TYPES.a8 = 'click';
  ACTIONS.a8 = function (el, event) {
    window.__ready(function(){openNodeDeepDive('cfo_approval')}, this)
  };
  ACTION_TYPES.a9 = 'click';
  ACTIONS.a9 = function (el, event) {
    window.__ready(function(){openAwsCedarModal()}, this)
  };
  ACTION_TYPES.a10 = 'change';
  ACTIONS.a10 = function (el, event) {
    window.__ready(function(){applyLandingCedarCase(this.value)}, this)
  };
  ACTION_TYPES.a11 = 'click';
  ACTIONS.a11 = function (el, event) {
    window.__ready(function(){runLandingCedarEvaluation()}, this)
  };
  ACTION_TYPES.a12 = 'click';
  ACTIONS.a12 = function (el, event) {
    window.__ready(function(){downloadMerkleCertificate('AUDIT-LEDGER-2026')}, this)
  };
  ACTION_TYPES.a13 = 'click';
  ACTIONS.a13 = function (el, event) {
    window.__ready(function(){selectLandingScenario('hdfc_504')}, this)
  };
  ACTION_TYPES.a14 = 'click';
  ACTIONS.a14 = function (el, event) {
    window.__ready(function(){selectLandingScenario('upi_u16')}, this)
  };
  ACTION_TYPES.a15 = 'click';
  ACTIONS.a15 = function (el, event) {
    window.__ready(function(){selectLandingScenario('card_token')}, this)
  };
  ACTION_TYPES.a16 = 'click';
  ACTIONS.a16 = function (el, event) {
    window.__ready(function(){selectLandingScenario('high_val_invoice')}, this)
  };
  ACTION_TYPES.a17 = 'click';
  ACTIONS.a17 = function (el, event) {
    window.__ready(function(){runLandingSandboxSimulation()}, this)
  };
  ACTION_TYPES.a18 = 'click';
  ACTIONS.a18 = function (el, event) {
    window.__ready(function(){inspectPipelineStage(0)}, this)
  };
  ACTION_TYPES.a19 = 'click';
  ACTIONS.a19 = function (el, event) {
    window.__ready(function(){inspectPipelineStage(1)}, this)
  };
  ACTION_TYPES.a20 = 'click';
  ACTIONS.a20 = function (el, event) {
    window.__ready(function(){inspectPipelineStage(2)}, this)
  };
  ACTION_TYPES.a21 = 'click';
  ACTIONS.a21 = function (el, event) {
    window.__ready(function(){inspectPipelineStage(3)}, this)
  };
  ACTION_TYPES.a22 = 'click';
  ACTIONS.a22 = function (el, event) {
    window.__ready(function(){inspectPipelineStage(4)}, this)
  };
  ACTION_TYPES.a23 = 'click';
  ACTIONS.a23 = function (el, event) {
    window.__ready(function(){playLandingVoiceDemo('telugu')}, this)
  };
  ACTION_TYPES.a24 = 'click';
  ACTIONS.a24 = function (el, event) {
    window.__ready(function(){playLandingVoiceDemo('hindi')}, this)
  };
  ACTION_TYPES.a25 = 'click';
  ACTIONS.a25 = function (el, event) {
    window.__ready(function(){playLandingVoiceDemo('english')}, this)
  };
  ACTION_TYPES.a26 = 'click';
  ACTIONS.a26 = function (el, event) {
    window.__ready(function(){playLandingVoiceDemo(window.landingGateway ? window.landingGateway.activeVoiceLang || 'telugu' : 'telugu')}, this)
  };
  ACTION_TYPES.a27 = 'click';
  ACTIONS.a27 = function (el, event) {
    launchControlPlane('deep_loop')
  };
  ACTION_TYPES.a28 = 'input';
  ACTIONS.a28 = function (el, event) {
    window.__ready(function(){updateLandingRoiCalculator()}, this)
  };
  ACTION_TYPES.a29 = 'click';
  ACTIONS.a29 = function (el, event) {
    openFeatureDetailModal('overview')
  };
  ACTION_TYPES.a30 = 'click';
  ACTIONS.a30 = function (el, event) {
    openFeatureDetailModal('npci_switch');
  };
  ACTION_TYPES.a31 = 'click';
  ACTIONS.a31 = function (el, event) {
    openFeatureDetailModal('audit_ledger');
  };
  ACTION_TYPES.a32 = 'click';
  ACTIONS.a32 = function (el, event) {
    openFeatureDetailModal('fast_loop');
  };
  ACTION_TYPES.a33 = 'click';
  ACTIONS.a33 = function (el, event) {
    openFeatureDetailModal('deep_loop');
  };
  ACTION_TYPES.a34 = 'click';
  ACTIONS.a34 = function (el, event) {
    openFeatureDetailModal('bulk_recovery');
  };
  ACTION_TYPES.a35 = 'click';
  ACTIONS.a35 = function (el, event) {
    openFeatureDetailModal('financial_yield');
  };
  ACTION_TYPES.a36 = 'click';
  ACTIONS.a36 = function (el, event) {
    openFeatureDetailModal('card_tokens');
  };
  ACTION_TYPES.a37 = 'click';
  ACTIONS.a37 = function (el, event) {
    openFeatureDetailModal('ptp_calendar');
  };
  ACTION_TYPES.a38 = 'click';
  ACTIONS.a38 = function (el, event) {
    openFeatureDetailModal('overview');
  };
  ACTION_TYPES.a39 = 'click';
  ACTIONS.a39 = function (el, event) {
    openFeatureDetailModal('policy_engine');
  };
  ACTION_TYPES.a40 = 'click';
  ACTIONS.a40 = function (el, event) {
    openFeatureDetailModal('evaluation');
  };
  ACTION_TYPES.a41 = 'click';
  ACTIONS.a41 = function (el, event) {
    openFeatureDetailModal('red_team');
  };
  ACTION_TYPES.a42 = 'click';
  ACTIONS.a42 = function (el, event) {
    openFeatureDetailModal('ai_recovery');
  };
  ACTION_TYPES.a43 = 'click';
  ACTIONS.a43 = function (el, event) {
    openFeatureDetailModal('payment_failure');
  };
  ACTION_TYPES.a44 = 'click';
  ACTIONS.a44 = function (el, event) {
    openFeatureDetailModal('b2b_dispute');
  };
  ACTION_TYPES.a45 = 'click';
  ACTIONS.a45 = function (el, event) {
    openFeatureDetailModal('architecture_page');
  };
  ACTION_TYPES.a46 = 'click';
  ACTIONS.a46 = function (el, event) {
    openFeatureDetailModal('docs_hub');
  };
  ACTION_TYPES.a47 = 'click';
  ACTIONS.a47 = function (el, event) {
    window.__ready(function(){toggleMobileMenu()}, this)
  };
  ACTION_TYPES.a48 = 'click';
  ACTIONS.a48 = function (el, event) {
    window.__ready(function(){switchNavTab('overview')}, this)
  };
  ACTION_TYPES.a49 = 'click';
  ACTIONS.a49 = function (el, event) {
    toggleDesktopSidebar()
  };
  ACTION_TYPES.a50 = 'click';
  ACTIONS.a50 = function (el, event) {
    window.__ready(function(){openCommandPalette()}, this)
  };
  ACTION_TYPES.a51 = 'click';
  ACTIONS.a51 = function (el, event) {
    window.__ready(function(){toggleScenariosMenu()}, this)
  };
  ACTION_TYPES.a52 = 'click';
  ACTIONS.a52 = function (el, event) {
    window.__ready(function(){closeScenariosMenu(); startGuidedTour();}, this)
  };
  ACTION_TYPES.a53 = 'click';
  ACTIONS.a53 = function (el, event) {
    window.__ready(function(){closeScenariosMenu(); runBenchmarkAction();}, this)
  };
  ACTION_TYPES.a54 = 'click';
  ACTIONS.a54 = function (el, event) {
    window.__ready(function(){selectScenario('A')}, this)
  };
  ACTION_TYPES.a55 = 'click';
  ACTIONS.a55 = function (el, event) {
    window.__ready(function(){selectScenario('B')}, this)
  };
  ACTION_TYPES.a56 = 'click';
  ACTIONS.a56 = function (el, event) {
    window.__ready(function(){selectScenario('C')}, this)
  };
  ACTION_TYPES.a57 = 'click';
  ACTIONS.a57 = function (el, event) {
    window.__ready(function(){selectScenario('D')}, this)
  };
  ACTION_TYPES.a58 = 'click';
  ACTIONS.a58 = function (el, event) {
    window.__ready(function(){selectScenario('E')}, this)
  };
  ACTION_TYPES.a59 = 'error';
  ACTIONS.a59 = function (el, event) {
    this.src='/-OmniRevive-OS/assets/aws_logo.png'
  };
  ACTION_TYPES.a60 = 'click';
  ACTIONS.a60 = function (el, event) {
    window.__ready(function(){switchNavTab('overview'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a61 = 'click';
  ACTIONS.a61 = function (el, event) {
    window.__ready(function(){switchNavTab('fast_loop'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a62 = 'click';
  ACTIONS.a62 = function (el, event) {
    window.__ready(function(){switchNavTab('deep_loop'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a63 = 'click';
  ACTIONS.a63 = function (el, event) {
    window.__ready(function(){switchNavTab('bulk_recovery'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a64 = 'click';
  ACTIONS.a64 = function (el, event) {
    window.__ready(function(){switchNavTab('financial_yield'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a65 = 'click';
  ACTIONS.a65 = function (el, event) {
    window.__ready(function(){switchNavTab('npci_switch'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a66 = 'click';
  ACTIONS.a66 = function (el, event) {
    window.__ready(function(){switchNavTab('card_tokens'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a67 = 'click';
  ACTIONS.a67 = function (el, event) {
    window.__ready(function(){switchNavTab('ptp_calendar'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a68 = 'click';
  ACTIONS.a68 = function (el, event) {
    window.__ready(function(){switchNavTab('policy_engine'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a69 = 'click';
  ACTIONS.a69 = function (el, event) {
    window.__ready(function(){switchNavTab('red_team'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a70 = 'click';
  ACTIONS.a70 = function (el, event) {
    window.__ready(function(){switchNavTab('audit_ledger'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a71 = 'click';
  ACTIONS.a71 = function (el, event) {
    window.__ready(function(){switchNavTab('benchmark'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a72 = 'click';
  ACTIONS.a72 = function (el, event) {
    window.__ready(function(){switchNavTab('evaluation'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a73 = 'click';
  ACTIONS.a73 = function (el, event) {
    window.__ready(function(){switchNavTab('analytics'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a74 = 'click';
  ACTIONS.a74 = function (el, event) {
    window.__ready(function(){switchNavTab('configuration'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a75 = 'click';
  ACTIONS.a75 = function (el, event) {
    window.__ready(function(){switchNavTab('logs'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a76 = 'click';
  ACTIONS.a76 = function (el, event) {
    window.__ready(function(){switchNavTab('alerts'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a77 = 'click';
  ACTIONS.a77 = function (el, event) {
    window.__ready(function(){switchNavTab('cfo_approvals'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a78 = 'click';
  ACTIONS.a78 = function (el, event) {
    window.__ready(function(){switchNavTab('docs'); toggleMobileMenu();}, this)
  };
  ACTION_TYPES.a79 = 'click';
  ACTIONS.a79 = function (el, event) {
    window.__ready(function(){switchNavTab('fast_loop')}, this)
  };
  ACTION_TYPES.a80 = 'click';
  ACTIONS.a80 = function (el, event) {
    window.__ready(function(){switchNavTab('deep_loop')}, this)
  };
  ACTION_TYPES.a81 = 'click';
  ACTIONS.a81 = function (el, event) {
    window.__ready(function(){switchNavTab('bulk_recovery')}, this)
  };
  ACTION_TYPES.a82 = 'click';
  ACTIONS.a82 = function (el, event) {
    window.__ready(function(){switchNavTab('financial_yield')}, this)
  };
  ACTION_TYPES.a83 = 'click';
  ACTIONS.a83 = function (el, event) {
    window.__ready(function(){switchNavTab('npci_switch')}, this)
  };
  ACTION_TYPES.a84 = 'click';
  ACTIONS.a84 = function (el, event) {
    window.__ready(function(){switchNavTab('card_tokens')}, this)
  };
  ACTION_TYPES.a85 = 'click';
  ACTIONS.a85 = function (el, event) {
    window.__ready(function(){switchNavTab('ptp_calendar')}, this)
  };
  ACTION_TYPES.a86 = 'click';
  ACTIONS.a86 = function (el, event) {
    window.__ready(function(){switchNavTab('policy_engine')}, this)
  };
  ACTION_TYPES.a87 = 'click';
  ACTIONS.a87 = function (el, event) {
    window.__ready(function(){switchNavTab('red_team')}, this)
  };
  ACTION_TYPES.a88 = 'click';
  ACTIONS.a88 = function (el, event) {
    window.__ready(function(){switchNavTab('audit_ledger')}, this)
  };
  ACTION_TYPES.a89 = 'click';
  ACTIONS.a89 = function (el, event) {
    window.__ready(function(){switchNavTab('benchmark')}, this)
  };
  ACTION_TYPES.a90 = 'click';
  ACTIONS.a90 = function (el, event) {
    window.__ready(function(){switchNavTab('evaluation')}, this)
  };
  ACTION_TYPES.a91 = 'click';
  ACTIONS.a91 = function (el, event) {
    window.__ready(function(){switchNavTab('analytics')}, this)
  };
  ACTION_TYPES.a92 = 'click';
  ACTIONS.a92 = function (el, event) {
    window.__ready(function(){switchNavTab('configuration')}, this)
  };
  ACTION_TYPES.a93 = 'click';
  ACTIONS.a93 = function (el, event) {
    window.__ready(function(){switchNavTab('logs')}, this)
  };
  ACTION_TYPES.a94 = 'click';
  ACTIONS.a94 = function (el, event) {
    window.__ready(function(){switchNavTab('alerts')}, this)
  };
  ACTION_TYPES.a95 = 'click';
  ACTIONS.a95 = function (el, event) {
    window.__ready(function(){switchNavTab('cfo_approvals')}, this)
  };
  ACTION_TYPES.a96 = 'click';
  ACTIONS.a96 = function (el, event) {
    window.__ready(function(){switchNavTab('docs')}, this)
  };
  ACTION_TYPES.a97 = 'click';
  ACTIONS.a97 = function (el, event) {
    window.__ready(function(){refreshNPCITelemetryGrid()}, this)
  };
  ACTION_TYPES.a98 = 'click';
  ACTIONS.a98 = function (el, event) {
    window.__ready(function(){simulateBankDegradation('SBI')}, this)
  };
  ACTION_TYPES.a99 = 'click';
  ACTIONS.a99 = function (el, event) {
    window.__ready(function(){endLiveVoiceCall()}, this)
  };
  ACTION_TYPES.a100 = 'click';
  ACTIONS.a100 = function (el, event) {
    window.__ready(function(){toggleMicrophoneSTT()}, this)
  };
  ACTION_TYPES.a101 = 'click';
  ACTIONS.a101 = function (el, event) {
    window.__ready(function(){toggleLiveVoiceCall()}, this)
  };
  ACTION_TYPES.a102 = 'change';
  ACTIONS.a102 = function (el, event) {
    window.__ready(function(){changeNeuralVoice(this.value)}, this)
  };
  ACTION_TYPES.a103 = 'click';
  ACTIONS.a103 = function (el, event) {
    window.__ready(function(){replayLastSpeech()}, this)
  };
  ACTION_TYPES.a104 = 'click';
  ACTIONS.a104 = function (el, event) {
    window.__ready(function(){stopSpeaking()}, this)
  };
  ACTION_TYPES.a105 = 'click';
  ACTIONS.a105 = function (el, event) {
    window.__ready(function(){openDispatchedEmailModal()}, this)
  };
  ACTION_TYPES.a106 = 'click';
  ACTIONS.a106 = function (el, event) {
    window.__ready(function(){openWhatsAppPreviewModal()}, this)
  };
  ACTION_TYPES.a107 = 'click';
  ACTIONS.a107 = function (el, event) {
    window.__ready(function(){runLiveAttack(1)}, this)
  };
  ACTION_TYPES.a108 = 'click';
  ACTIONS.a108 = function (el, event) {
    window.__ready(function(){runLiveAttack(2)}, this)
  };
  ACTION_TYPES.a109 = 'click';
  ACTIONS.a109 = function (el, event) {
    window.__ready(function(){runLiveAttack(3)}, this)
  };
  ACTION_TYPES.a110 = 'click';
  ACTIONS.a110 = function (el, event) {
    window.__ready(function(){runLiveAttack(4)}, this)
  };
  ACTION_TYPES.a111 = 'click';
  ACTIONS.a111 = function (el, event) {
    window.__ready(function(){runLiveAttack(5)}, this)
  };
  ACTION_TYPES.a112 = 'click';
  ACTIONS.a112 = function (el, event) {
    window.__ready(function(){runLiveAttack(6)}, this)
  };
  ACTION_TYPES.a113 = 'click';
  ACTIONS.a113 = function (el, event) {
    window.__ready(function(){runBenchmarkAction()}, this)
  };
  ACTION_TYPES.a114 = 'click';
  ACTIONS.a114 = function (el, event) {
    window.__ready(function(){downloadAuditCertificate()}, this)
  };
  ACTION_TYPES.a115 = 'click';
  ACTIONS.a115 = function (el, event) {
    window.__ready(function(){verifyAuditLedgerIntegrity()}, this)
  };
  ACTION_TYPES.a116 = 'click';
  ACTIONS.a116 = function (el, event) {
    window.__ready(function(){loadPTPRecords()}, this)
  };
  ACTION_TYPES.a117 = 'change';
  ACTIONS.a117 = function (el, event) {
    window.__ready(function(){renderWeibullCurve()}, this)
  };
  ACTION_TYPES.a118 = 'click';
  ACTIONS.a118 = function (el, event) {
    window.__ready(function(){refreshFullNPCISwitchView()}, this)
  };
  ACTION_TYPES.a119 = 'click';
  ACTIONS.a119 = function (el, event) {
    window.__ready(function(){injectSimulatedNPCIStatus()}, this)
  };
  ACTION_TYPES.a120 = 'click';
  ACTIONS.a120 = function (el, event) {
    window.__ready(function(){generateAndLoadSampleCsv()}, this)
  };
  ACTION_TYPES.a121 = 'click';
  ACTIONS.a121 = function (el, event) {
    window.__ready(function(){exportBatchResolutionCsv()}, this)
  };
  ACTION_TYPES.a122 = 'click';
  ACTIONS.a122 = function (el, event) {
    document.getElementById('bulk-csv-input').click()
  };
  ACTION_TYPES.a123 = 'change';
  ACTIONS.a123 = function (el, event) {
    window.__ready(function(){handleBulkCsvFileSelected(event)}, this)
  };
  ACTION_TYPES.a124 = 'click';
  ACTIONS.a124 = function (el, event) {
    window.__ready(function(){inspectCardTokenAction()}, this)
  };
  ACTION_TYPES.a125 = 'input';
  ACTIONS.a125 = function (el, event) {
    window.__ready(function(){updateLiveRoiCalculator()}, this)
  };
  ACTION_TYPES.a126 = 'input';
  ACTIONS.a126 = function (el, event) {
    window.__ready(function(){renderWeibullCurve()}, this)
  };
  ACTION_TYPES.a127 = 'click';
  ACTIONS.a127 = function (el, event) {
    window.__ready(function(){saveConfigurationSettings()}, this)
  };
  ACTION_TYPES.a128 = 'click';
  ACTIONS.a128 = function (el, event) {
    window.__ready(function(){copyLogsToClipboard()}, this)
  };
  ACTION_TYPES.a129 = 'click';
  ACTIONS.a129 = function (el, event) {
    window.__ready(function(){clearLogsView()}, this)
  };
  ACTION_TYPES.a130 = 'click';
  ACTIONS.a130 = function (el, event) {
    window.__ready(function(){loadLiveLogs()}, this)
  };
  ACTION_TYPES.a131 = 'click';
  ACTIONS.a131 = function (el, event) {
    window.__ready(function(){filterLogsBy('ALL')}, this)
  };
  ACTION_TYPES.a132 = 'click';
  ACTIONS.a132 = function (el, event) {
    window.__ready(function(){filterLogsBy('INFO')}, this)
  };
  ACTION_TYPES.a133 = 'click';
  ACTIONS.a133 = function (el, event) {
    window.__ready(function(){filterLogsBy('POLICY')}, this)
  };
  ACTION_TYPES.a134 = 'click';
  ACTIONS.a134 = function (el, event) {
    window.__ready(function(){filterLogsBy('SECURITY')}, this)
  };
  ACTION_TYPES.a135 = 'click';
  ACTIONS.a135 = function (el, event) {
    window.__ready(function(){filterLogsBy('ALERT')}, this)
  };
  ACTION_TYPES.a136 = 'click';
  ACTIONS.a136 = function (el, event) {
    window.__ready(function(){triggerSimulatedSecurityAlert()}, this)
  };
  ACTION_TYPES.a137 = 'click';
  ACTIONS.a137 = function (el, event) {
    window.__ready(function(){triggerFastLoopPipeline()}, this)
  };
  ACTION_TYPES.a138 = 'change';
  ACTIONS.a138 = function (el, event) {
    document.querySelectorAll('#voice-custom-speech').forEach(el => el.value = this.value)
  };
  ACTION_TYPES.a139 = 'click';
  ACTIONS.a139 = function (el, event) {
    window.__ready(function(){triggerVoiceTurnAction()}, this)
  };
  ACTION_TYPES.a140 = 'click';
  ACTIONS.a140 = function (el, event) {
    window.__ready(function(){openDetailedBenchmarkSuite()}, this)
  };
  ACTION_TYPES.a141 = 'click';
  ACTIONS.a141 = function (el, event) {
    window.__ready(function(){if(event.target===this) closeCommandPalette()}, this)
  };
  ACTION_TYPES.a142 = 'click';
  ACTIONS.a142 = function (el, event) {
    event.stopPropagation()
  };
  ACTION_TYPES.a143 = 'input';
  ACTIONS.a143 = function (el, event) {
    window.__ready(function(){filterCommandPalette(this.value)}, this)
  };
  ACTION_TYPES.a144 = 'click';
  ACTIONS.a144 = function (el, event) {
    window.__ready(function(){if(event.target===this) closeWhatsAppPreviewModal()}, this)
  };
  ACTION_TYPES.a145 = 'click';
  ACTIONS.a145 = function (el, event) {
    window.__ready(function(){closeWhatsAppPreviewModal()}, this)
  };
  ACTION_TYPES.a146 = 'click';
  ACTIONS.a146 = function (el, event) {
    window.__ready(function(){simulateUpiAppPayment('UPI Intent')}, this)
  };
  ACTION_TYPES.a147 = 'click';
  ACTIONS.a147 = function (el, event) {
    window.__ready(function(){simulateUpiAppPayment('GPay')}, this)
  };
  ACTION_TYPES.a148 = 'click';
  ACTIONS.a148 = function (el, event) {
    window.__ready(function(){simulateUpiAppPayment('PhonePe')}, this)
  };
  ACTION_TYPES.a149 = 'click';
  ACTIONS.a149 = function (el, event) {
    window.__ready(function(){simulateUpiAppPayment('Paytm')}, this)
  };
  ACTION_TYPES.a150 = 'click';
  ACTIONS.a150 = function (el, event) {
    window.__ready(function(){toggleWhatsAppQrCode()}, this)
  };
  ACTION_TYPES.a151 = 'click';
  ACTIONS.a151 = function (el, event) {
    window.__ready(function(){simulateUpiAppPayment('UPI QR Scan')}, this)
  };
  ACTION_TYPES.a152 = 'click';
  ACTIONS.a152 = function (el, event) {
    window.__ready(function(){copyUpiIntentUri()}, this)
  };
  ACTION_TYPES.a153 = 'click';
  ACTIONS.a153 = function (el, event) {
    window.__ready(function(){if(event.target===this) closeDispatchedEmailModal()}, this)
  };
  ACTION_TYPES.a154 = 'click';
  ACTIONS.a154 = function (el, event) {
    window.__ready(function(){closeDispatchedEmailModal()}, this)
  };
  ACTION_TYPES.a155 = 'click';
  ACTIONS.a155 = function (el, event) {
    window.__ready(function(){closeAwsCedarModal()}, this)
  };
  ACTION_TYPES.a156 = 'change';
  ACTIONS.a156 = function (el, event) {
    window.__ready(function(){applyCedarTestCase(this.value)}, this)
  };
  ACTION_TYPES.a157 = 'click';
  ACTIONS.a157 = function (el, event) {
    window.__ready(function(){runCedarTestEvaluation()}, this)
  };
  ACTION_TYPES.a158 = 'click';
  ACTIONS.a158 = function (el, event) {
    window.__ready(function(){closeSecurityShieldModal()}, this)
  };
  ACTION_TYPES.a159 = 'input';
  ACTIONS.a159 = function (el, event) {
    window.__ready(function(){testLivePiiMasking()}, this)
  };
  ACTION_TYPES.a160 = 'click';
  ACTIONS.a160 = function (el, event) {
    window.__ready(function(){testLivePiiMasking()}, this)
  };
  ACTION_TYPES.a161 = 'click';
  ACTIONS.a161 = function (el, event) {
    window.__ready(function(){closeContext7Modal()}, this)
  };
  ACTION_TYPES.a162 = 'click';
  ACTIONS.a162 = function (el, event) {
    window.__ready(function(){fetchContext7Telemetry()}, this)
  };
  ACTION_TYPES.a163 = 'click';
  ACTIONS.a163 = function (el, event) {
    window.__copilotClick()
  };
  ACTION_TYPES.a164 = 'error';
  ACTIONS.a164 = function (el, event) {
    this.onerror=null; this.src='/-OmniRevive-OS/assets/copilot_avatar.jpg'; this.onerror=function(){this.src=window.COPILOT_AVATAR_FALLBACK;};
  };
  ACTION_TYPES.a165 = 'click';
  ACTIONS.a165 = function (el, event) {
    window.__ready(function(){minimizeCopilotDrawer()}, this)
  };
  ACTION_TYPES.a166 = 'click';
  ACTIONS.a166 = function (el, event) {
    window.__ready(function(){toggleAiCopilotDrawer()}, this)
  };
  ACTION_TYPES.a167 = 'click';
  ACTIONS.a167 = function (el, event) {
    window.__ready(function(){setCopilotMode('Ask')}, this)
  };
  ACTION_TYPES.a168 = 'click';
  ACTIONS.a168 = function (el, event) {
    window.__ready(function(){setCopilotMode('Investigate')}, this)
  };
  ACTION_TYPES.a169 = 'click';
  ACTIONS.a169 = function (el, event) {
    window.__ready(function(){setCopilotMode('Explain')}, this)
  };
  ACTION_TYPES.a170 = 'click';
  ACTIONS.a170 = function (el, event) {
    window.__ready(function(){setCopilotMode('Explore')}, this)
  };
  ACTION_TYPES.a171 = 'click';
  ACTIONS.a171 = function (el, event) {
    window.__ready(function(){speakLastCopilotMessage(this)}, this)
  };
  ACTION_TYPES.a172 = 'click';
  ACTIONS.a172 = function (el, event) {
    window.__ready(function(){triggerCopilotSuggestion('whats_happening_today')}, this)
  };
  ACTION_TYPES.a173 = 'click';
  ACTIONS.a173 = function (el, event) {
    window.__ready(function(){triggerCopilotSuggestion('find_failed_payments')}, this)
  };
  ACTION_TYPES.a174 = 'click';
  ACTIONS.a174 = function (el, event) {
    window.__ready(function(){triggerCopilotSuggestion('show_revenue_at_risk')}, this)
  };
  ACTION_TYPES.a175 = 'click';
  ACTIONS.a175 = function (el, event) {
    window.__ready(function(){triggerCopilotSuggestion('analyze_recovery_rate')}, this)
  };
  ACTION_TYPES.a176 = 'click';
  ACTIONS.a176 = function (el, event) {
    window.__ready(function(){triggerCopilotSuggestion('explain_this_metric')}, this)
  };
  ACTION_TYPES.a177 = 'click';
  ACTIONS.a177 = function (el, event) {
    window.__ready(function(){triggerCopilotSuggestion('start_guided_tour')}, this)
  };
  ACTION_TYPES.a178 = 'submit';
  ACTIONS.a178 = function (el, event) {
    window.__ready(function(){handleCopilotCustomQuery(event)}, this)
  };
  ACTION_TYPES.a179 = 'click';
  ACTIONS.a179 = function (el, event) {
    window.__ready(function(){copilotAttachFilePrompt()}, this)
  };
  ACTION_TYPES.a180 = 'click';
  ACTIONS.a180 = function (el, event) {
    window.__ready(function(){if(event.target === this) closeNodeDeepDive();}, this)
  };
  ACTION_TYPES.a181 = 'click';
  ACTIONS.a181 = function (el, event) {
    window.__ready(function(){closeNodeDeepDive()}, this)
  };
  ACTION_TYPES.a182 = 'click';
  ACTIONS.a182 = function (el, event) {
    window.__ready(function(){downloadMerkleCertificate('CERT-ORX-9921')}, this)
  };
  ACTION_TYPES.a183 = 'click';
  ACTIONS.a183 = function (el, event) {
    window.__ready(function(){closeCommandPalette()}, this)
  };
  ACTION_TYPES.a184 = 'click';
  ACTIONS.a184 = function (el, event) {
    executePaletteAction('simulate_hdfc_504')
  };
  ACTION_TYPES.a185 = 'click';
  ACTIONS.a185 = function (el, event) {
    executePaletteAction('open_copilot')
  };
  ACTION_TYPES.a186 = 'click';
  ACTIONS.a186 = function (el, event) {
    executePaletteAction('open_cedar')
  };
  ACTION_TYPES.a187 = 'click';
  ACTIONS.a187 = function (el, event) {
    executePaletteAction('launch_control_plane')
  };
  ACTION_TYPES.a188 = 'click';
  ACTIONS.a188 = function (el, event) {
    executePaletteAction('toggle_theme')
  };
  ACTION_TYPES.a189 = 'click';
  ACTIONS.a189 = function (el, event) {
    executePaletteAction('toggle_sound')
  };
  ACTION_TYPES.a190 = 'click';
  ACTIONS.a190 = function (el, event) {
    dismissCookieBanner('declined')
  };
  ACTION_TYPES.a191 = 'click';
  ACTIONS.a191 = function (el, event) {
    dismissCookieBanner('accepted')
  };

  var RESOURCE_TYPES = {};
  ['stopProp','removeSelf','speakLast','imgFallback','instance'].forEach(function (n) { ACTION_TYPES[n] = 'click'; });
  ACTION_TYPES.imgFallback = 'error';
  ['dyn','featureGo','railDeepDive','railSelect','railRecover','railToggle','workbench'].forEach(function (n) { ACTION_TYPES[n] = 'click'; });
  RESOURCE_TYPES.a59 = 'error';
  RESOURCE_TYPES.a164 = 'error';


  // Actions for markup built at runtime: the arguments ride on data attributes so
  // nothing has to be evaluated as a string.
  ACTIONS.dyn = function (el) {
    var name = el.getAttribute('data-fn');
    var fn = name ? window[name] : null;
    var args = [];
    for (var i = 1; i <= 3; i++) {
      var v = el.getAttribute('data-a' + i);
      if (v === null) break;
      args.push(v);
    }
    if (typeof fn === 'function') fn.apply(el, args);
  };
  ACTIONS.featureGo = function (el) {
    if (typeof window.closeFeatureDetailModal === 'function') window.closeFeatureDetailModal();
    if (typeof window.launchControlPlane === 'function') window.launchControlPlane(el.getAttribute('data-a1'));
  };
  ACTIONS.railDeepDive = function (el, event) {
    if (event && event.target && event.target.closest && (event.target.closest('button') || event.target.closest('a'))) return;
    if (typeof window.toggleRailDeepDive === 'function') window.toggleRailDeepDive(el.getAttribute('data-a1'));
  };
  ACTIONS.railSelect = function (el, event) {
    if (event && event.stopPropagation) event.stopPropagation();
    if (typeof window.selectRail === 'function') window.selectRail(el.getAttribute('data-a1'), el.getAttribute('data-a2'));
  };
  ACTIONS.railRecover = function (el, event) {
    if (event && event.stopPropagation) event.stopPropagation();
    if (typeof window.simulateRailRecovery === 'function') window.simulateRailRecovery(el.getAttribute('data-a1'), el.getAttribute('data-a2'));
  };
  ACTIONS.railToggle = function (el, event) {
    if (event && event.stopPropagation) event.stopPropagation();
    if (typeof window.toggleRailDeepDive === 'function') window.toggleRailDeepDive(el.getAttribute('data-a1'));
  };
  ACTIONS.workbench = function (el, event) {
    if (event && event.stopPropagation) event.stopPropagation();
    if (typeof window.runWorkbenchScenario === 'function') window.runWorkbenchScenario(el.getAttribute('data-a1'), el.getAttribute('data-a2'), el.getAttribute('data-a3'));
  };


  ACTIONS.stopProp = function (el, event) { if (event && event.stopPropagation) event.stopPropagation(); };
  ACTIONS.removeSelf = function (el) { if (el && el.parentElement && el.parentElement.parentElement) el.parentElement.parentElement.remove(); };
  ACTIONS.speakLast = function (el) { if (typeof window.speakLastCopilotMessage === 'function') window.speakLastCopilotMessage(el); };
  ACTIONS.imgFallback = function (el) {
    el.onerror = null;
    el.src = '/-OmniRevive-OS/assets/copilot_avatar.jpg';
    el.onerror = function () { el.src = (window.COPILOT_AVATAR_FALLBACK || '/-OmniRevive-OS/copilot_avatar.jpg'); };
  };
  ACTIONS.instance = function (el) {
    var inst = window._serverReachMatrixInstance;
    var method = el.getAttribute('data-m');
    var arg = el.getAttribute('data-a1');
    if (inst && typeof inst[method] === 'function') { arg === null ? inst[method]() : inst[method](arg); }
  };

  function run(el, event) {
    var name = el.getAttribute('data-inline');
    var fn = ACTIONS[name];
    if (!fn) return;
    try { fn.call(el, el, event); } catch (e) { console.error('inline action ' + name + ' failed', e); }
  }

  ['click','change','input','submit','keydown','mouseover','dblclick','focus'].forEach(function (type) {
    document.addEventListener(type, function (ev) {
      var target = ev.target;
      var el = target && target.closest ? target.closest('[data-inline]') : null;
      // Walk up to the first element whose action handles this event type. A
      // decorative child can carry its own action of a different type (the
      // copilot pill's avatar carries the image error fallback), and it must
      // not swallow a click meant for the button that contains it.
      while (el) {
        var name = el.getAttribute('data-inline');
        if (!ACTION_TYPES[name] || ACTION_TYPES[name] === type) break;
        el = el.parentElement && el.parentElement.closest ? el.parentElement.closest('[data-inline]') : null;
      }
      if (!el) return;
      run(el, ev);
    }, true);
  });

  // Resource load/error events must not be intercepted at document level: a
  // capture listener for 'load' there stops the document ever reaching
  // readyState complete. Attach those per element instead, and replay any
  // failure that happened before this script could see it.
  function wireResourceHandlers() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-inline]'), function (el) {
      var name = el.getAttribute('data-inline');
      var type = RESOURCE_TYPES[name];
      if (!type) return;
      el.addEventListener(type, function (ev) { run(el, ev); });
      if (type === 'error' && el.tagName === 'IMG' && el.complete && el.naturalWidth === 0) {
        run(el, { type: 'error', target: el });
      }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wireResourceHandlers);
  else wireResourceHandlers();

  // The two stylesheets that load without blocking render: media=print until
  // they arrive, then flipped here. Same behaviour, no inline handler.
  function enableDeferredStyles() {
    Array.prototype.forEach.call(document.querySelectorAll('link[data-defer-media]'), function (link) {
      link.media = 'all';
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', enableDeferredStyles);
  else enableDeferredStyles();
})();
