import 'package:flutter/material.dart';

class AuditScreen extends StatelessWidget {
  const AuditScreen({Key? key}) : super(key: key);

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final emerald = isDark ? const Color(0xFF34D399) : const Color(0xFF047857);
    final blue = isDark ? const Color(0xFF60A5FA) : const Color(0xFF0A58CA);
    final subtle = isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569);

    final List<Map<String, String>> blocks = [
      {
        'index': '#1842',
        'event': 'PAYMENT_RECOVERY_DISPATCHED',
        'hash': '0x9f82...1a3b',
        'prevHash': '0x7c41...8e21',
        'rail': 'JUSPAY_HYPERSDK',
        'status': 'SAMPLE'
      },
      {
        'index': '#1841',
        'event': 'CEDAR_POLICY_PASSED_RS204',
        'hash': '0x7c41...8e21',
        'prevHash': '0x3a19...99dc',
        'rail': 'POLICY_GATEWAY',
        'status': 'SAMPLE'
      },
      {
        'index': '#1840',
        'event': 'WEIBULL_WINDOW_CALIBRATED',
        'hash': '0x3a19...99dc',
        'prevHash': '0x110e...44f2',
        'rail': 'SURVIVAL_ENGINE',
        'status': 'SAMPLE'
      },
    ];

    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Semantics(
                  header: true,
                  child: const Text(
                    'SHA-256 Merkle Ledger',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w900),
                  ),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: emerald.withOpacity(0.15),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: emerald.withOpacity(0.3)),
                ),
                child: Text(
                  'Sample Preview',
                  style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: emerald),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            'Representative tamper-evident SHA-256 hash chain entries from local ledger verification.',
            style: TextStyle(
              fontSize: 12,
              color: subtle,
            ),
          ),
          const SizedBox(height: 16),

          // Merkle Block List
          ListView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: blocks.length,
            itemBuilder: (context, index) {
              final b = blocks[index];

              return MergeSemantics(
                child: Container(
                  margin: const EdgeInsets.only(bottom: 12),
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: isDark ? const Color(0xFF071328) : Colors.white,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: isDark ? const Color(0xFF142442) : const Color(0xFFE2E8F0),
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
                                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                  decoration: BoxDecoration(
                                    color: Colors.blue.withOpacity(0.12),
                                    borderRadius: BorderRadius.circular(6),
                                  ),
                                  child: Text(
                                    b['index']!,
                                    style: TextStyle(
                                      fontSize: 10,
                                      fontWeight: FontWeight.bold,
                                      fontFamily: 'monospace',
                                      color: blue,
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Flexible(
                                  child: Text(
                                    b['event']!,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                            decoration: BoxDecoration(
                              color: emerald.withOpacity(0.12),
                              borderRadius: BorderRadius.circular(6),
                            ),
                            child: Text(
                              b['status']!,
                              style: TextStyle(
                                fontSize: 9.5,
                                fontWeight: FontWeight.bold,
                                color: emerald,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Flexible(
                            child: Text(
                              'Merkle Root: ${b['hash']}',
                              style: TextStyle(
                                fontSize: 10.5,
                                fontFamily: 'monospace',
                                color: subtle,
                              ),
                            ),
                          ),
                          Flexible(
                            child: Text(
                              'Rail: ${b['rail']}',
                              textAlign: TextAlign.end,
                              style: TextStyle(
                                fontSize: 10.5,
                                color: subtle,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              );
            },
          ),
        ],
      ),
    );
  }
}
