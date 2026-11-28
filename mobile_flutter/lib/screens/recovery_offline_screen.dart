import 'package:flutter/material.dart';
import '../services/offline_mandate_service.dart';

class RecoveryOfflineScreen extends StatefulWidget {
  const RecoveryOfflineScreen({Key? key}) : super(key: key);

  @override
  State<RecoveryOfflineScreen> createState() => _RecoveryOfflineScreenState();
}

class _RecoveryOfflineScreenState extends State<RecoveryOfflineScreen> {
  final OfflineMandateService _service = OfflineMandateService();
  bool _isOnline = true;
  String _lastNotification = 'Listening for incoming FCM transaction recovery webhooks...';

  void _triggerSimulatedPushAlert() {
    setState(() {
      _lastNotification = '⚡ FCM PUSH [Priority=High]: Tx #TX_9814 failed (HDFC Switch Timeout). Tap to auto-retry via UPI Intent.';
    });
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        backgroundColor: const Color(0xFF0C55EA),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        content: Row(
          children: const [
            Icon(Icons.bolt, color: Colors.cyanAccent),
            SizedBox(width: 8),
            Expanded(
              child: Text(
                'FCM Alert: 1-Click UPI Recovery Available',
                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final emerald = isDark ? const Color(0xFF34D399) : const Color(0xFF047857);
    final blue = isDark ? const Color(0xFF60A5FA) : const Color(0xFF0A58CA);
    final amber = isDark ? const Color(0xFFFBBF24) : const Color(0xFFB45309);
    final subtleText = isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569);

    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Network & Sync Header Card
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              gradient: LinearGradient(
                colors: _isOnline
                    ? [const Color(0xFF072146), const Color(0xFF0C3C78)]
                    : [const Color(0xFF3B1818), const Color(0xFF6B1D1D)],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              borderRadius: BorderRadius.circular(16),
              border: Border.all(
                color: _isOnline ? Colors.blue.withOpacity(0.3) : Colors.red.withOpacity(0.4),
              ),
            ),
            child: Column(
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Expanded(
                      child: Row(
                        children: [
                          ExcludeSemantics(
                            child: Icon(
                              _isOnline ? Icons.wifi : Icons.wifi_off,
                              color: _isOnline ? const Color(0xFF34D399) : const Color(0xFFFCA5A5),
                              size: 24,
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  _isOnline ? 'NETWORK: ONLINE (4G/5G)' : 'NETWORK: OFFLINE CACHE',
                                  style: const TextStyle(
                                    fontWeight: FontWeight.bold,
                                    fontSize: 14,
                                    color: Colors.white,
                                  ),
                                ),
                                Text(
                                  _isOnline ? 'Automatic cloud sync enabled' : 'Mandates queued in local secure enclave',
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: Colors.white.withOpacity(0.9),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    Semantics(
                      label: 'Network online mode',
                      toggled: _isOnline,
                      child: Switch(
                        value: _isOnline,
                        activeColor: const Color(0xFF34D399),
                        onChanged: (val) {
                          setState(() {
                            _isOnline = val;
                            _service.setNetworkStatus(val);
                          });
                        },
                      ),
                    ),
                  ],
                ),
                const Divider(color: Colors.white24, height: 24),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  alignment: WrapAlignment.spaceBetween,
                  children: [
                    ElevatedButton.icon(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: const Color(0xFF0A58CA),
                        foregroundColor: Colors.white,
                        minimumSize: const Size(48, 44),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      ),
                      onPressed: () async {
                        final count = await _service.syncPendingQueue();
                        if (!mounted) return;
                        setState(() {});
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(content: Text('Successfully reconciled $count offline mandates!')),
                        );
                      },
                      icon: const Icon(Icons.sync, size: 16),
                      label: const Text('Reconcile Cloud', style: TextStyle(fontSize: 12, fontWeight: FontWeight.bold)),
                    ),
                    OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                        foregroundColor: Colors.white,
                        side: const BorderSide(color: Color(0xFF7DD3FC)),
                        minimumSize: const Size(48, 44),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      ),
                      onPressed: _triggerSimulatedPushAlert,
                      icon: const Icon(Icons.notification_add, size: 16),
                      label: const Text('Simulate FCM', style: TextStyle(fontSize: 12)),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Live Push Notification Channel Monitor
          Semantics(
            liveRegion: true,
            child: Container(
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: isDark ? const Color(0xFF06152D) : Colors.white,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: isDark ? const Color(0xFF142E5E) : const Color(0xFFE2E8F0)),
              ),
              child: Row(
                children: [
                  ExcludeSemantics(
                    child: Icon(Icons.notifications_active, color: amber, size: 20),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'FCM PUSH NOTIFICATION STREAM (SANDBOX)',
                          style: TextStyle(fontSize: 10, fontWeight: FontWeight.w900, color: subtleText),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          _lastNotification,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: isDark ? Colors.white : const Color(0xFF0F172A),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 20),

          // Section Header
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Semantics(
                  header: true,
                  child: const Text(
                    'Queued Offline Mandates & Failures',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                  ),
                ),
              ),
              Text(
                '${_service.currentQueue.length} Items',
                style: TextStyle(fontSize: 12, color: blue, fontWeight: FontWeight.bold),
              ),
            ],
          ),
          const SizedBox(height: 12),

          // Queue List
          ListView.separated(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: _service.currentQueue.length,
            separatorBuilder: (_, __) => const SizedBox(height: 10),
            itemBuilder: (context, index) {
              final item = _service.currentQueue[index];
              return Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: isDark ? const Color(0xFF071328) : Colors.white,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(
                    color: item.isSynced ? emerald.withOpacity(0.4) : (isDark ? const Color(0xFF1B2D4F) : const Color(0xFFE2E8F0)),
                  ),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(
                          child: Row(
                            children: [
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                                decoration: BoxDecoration(
                                  color: blue.withOpacity(0.12),
                                  borderRadius: BorderRadius.circular(6),
                                ),
                                child: Text(
                                  item.id,
                                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: blue),
                                ),
                              ),
                              const SizedBox(width: 8),
                              Flexible(
                                child: Text(
                                  item.merchantId,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        Text(
                          'INR ${item.amountInr.toStringAsFixed(2)}',
                          style: TextStyle(fontSize: 14, fontWeight: FontWeight.w900, color: emerald),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(
                      'Reason: ${item.failureReason}',
                      style: TextStyle(fontSize: 11, color: subtleText),
                    ),
                    Text(
                      'Payer VPA: ${item.customerVpa}',
                      style: TextStyle(fontSize: 11, color: subtleText),
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      alignment: WrapAlignment.spaceBetween,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                          decoration: BoxDecoration(
                            color: item.isSynced ? emerald.withOpacity(0.15) : amber.withOpacity(0.15),
                            borderRadius: BorderRadius.circular(6),
                          ),
                          child: Text(
                            item.syncStatus,
                            style: TextStyle(
                              fontSize: 10,
                              fontWeight: FontWeight.bold,
                              color: item.isSynced ? emerald : amber,
                            ),
                          ),
                        ),
                        if (!item.isSynced)
                          ElevatedButton.icon(
                            style: ElevatedButton.styleFrom(
                              backgroundColor: const Color(0xFF047857),
                              foregroundColor: Colors.white,
                              minimumSize: const Size(48, 40),
                              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
                            ),
                            onPressed: () async {
                              final success = await _service.authenticateBiometricsAndRetry(item.id);
                              if (!mounted) return;
                              setState(() {});
                              if (success) {
                                ScaffoldMessenger.of(context).showSnackBar(
                                  const SnackBar(content: Text('Biometric Verified! Simulated UPI Intent Queued.')),
                                );
                              }
                            },
                            icon: const Icon(Icons.fingerprint, size: 16),
                            label: const Text(
                              'Biometric UPI Retry',
                              style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold),
                            ),
                          ),
                      ],
                    ),
                  ],
                ),
              );
            },
          ),
        ],
      ),
    );
  }
}
