import 'package:flutter/material.dart';

class OverviewScreen extends StatelessWidget {
  const OverviewScreen({Key? key}) : super(key: key);

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final emerald = isDark ? const Color(0xFF34D399) : const Color(0xFF047857);
    final blue = isDark ? const Color(0xFF60A5FA) : const Color(0xFF0A58CA);
    final subtle = isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569);

    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Top Recovery KPI Banner
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              gradient: LinearGradient(
                colors: isDark
                    ? [const Color(0xFF0C2340), const Color(0xFF071328)]
                    : [const Color(0xFFE8F2FE), const Color(0xFFF4F8FE)],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              borderRadius: BorderRadius.circular(20),
              border: Border.all(
                color: isDark ? const Color(0xFF1E3A6A) : const Color(0xFFBFDBFE),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        ExcludeSemantics(
                          child: Container(
                            width: 8,
                            height: 8,
                            decoration: BoxDecoration(
                              color: emerald,
                              shape: BoxShape.circle,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Flexible(
                          child: Text(
                            'SANDBOX RECOVERY BENCHMARK',
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.bold,
                              letterSpacing: 1.0,
                              color: blue,
                            ),
                          ),
                        ),
                      ],
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                      decoration: BoxDecoration(
                        color: emerald.withOpacity(0.15),
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(color: emerald.withOpacity(0.4)),
                      ),
                      child: Text(
                        'SAFE_DEMO_MODE',
                        style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: emerald),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                const Text(
                  '₹4,15,450',
                  style: TextStyle(
                    fontSize: 32,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  'Simulated 100-Case Benchmark: 77.0% Tx Count (42.24% Net GMV)',
                  style: TextStyle(
                    fontSize: 12,
                    color: subtle,
                  ),
                ),
              ],
            ),
          ),

          const SizedBox(height: 20),
          Semantics(
            header: true,
            child: const Text(
              'Core Control Plane Invariants',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
            ),
          ),
          const SizedBox(height: 12),

          // Adaptive Metric Cards (safe across textScaleFactor changes)
          LayoutBuilder(
            builder: (context, constraints) {
              final isNarrow = MediaQuery.textScaleFactorOf(context) > 1.35 || constraints.maxWidth < 320;
              final cards = [
                _buildMetricCard(
                  title: 'CAS MUTEX GATE',
                  value: '0.23ms',
                  subtitle: 'Zero Double-Debits',
                  icon: Icons.lock_clock,
                  accentColor: blue,
                  isDark: isDark,
                ),
                _buildMetricCard(
                  title: 'WEIBULL HAZARD',
                  value: 'β = 0.74',
                  subtitle: 'Dynamic Retries',
                  icon: Icons.timeline,
                  accentColor: emerald,
                  isDark: isDark,
                ),
                _buildMetricCard(
                  title: 'CEDAR RUNTIME',
                  value: 'cedarpy Rust',
                  subtitle: 'RBI / TRAI Guard',
                  icon: Icons.shield,
                  accentColor: isDark ? const Color(0xFFA78BFA) : const Color(0xFF6D28D9),
                  isDark: isDark,
                ),
                _buildMetricCard(
                  title: 'MERKLE CHAIN',
                  value: '661+ Tests',
                  subtitle: 'SHA-256 Verified',
                  icon: Icons.verified_user,
                  accentColor: isDark ? const Color(0xFFFBBF24) : const Color(0xFFB45309),
                  isDark: isDark,
                ),
              ];
              if (isNarrow) {
                return Column(
                  children: cards
                      .map((c) => Padding(padding: const EdgeInsets.only(bottom: 12), child: c))
                      .toList(),
                );
              }
              return Column(
                children: [
                  IntrinsicHeight(
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Expanded(child: cards[0]),
                        const SizedBox(width: 12),
                        Expanded(child: cards[1]),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  IntrinsicHeight(
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Expanded(child: cards[2]),
                        const SizedBox(width: 12),
                        Expanded(child: cards[3]),
                      ],
                    ),
                  ),
                ],
              );
            },
          ),

          const SizedBox(height: 24),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Semantics(
                  header: true,
                  child: const Text(
                    'Simulated Payment Rails Telemetry',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                ),
              ),
              Text(
                'Sandbox Mode',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.bold,
                  color: emerald,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),

          // Rail status list (clearly labeled simulated)
          _buildRailTile('Juspay HyperSDK', '18.4ms Sim', 'Simulated', isDark),
          _buildRailTile('PhonePe UPI 2.0', '12.1ms Sim', 'Simulated', isDark),
          _buildRailTile('CRED High-Ticket', '22.0ms Sim', 'Simulated', isDark),
          _buildRailTile('Cashfree Payouts', '16.5ms Sim', 'Simulated', isDark),
          _buildRailTile('Razorpay Core', '14.2ms Sim', 'Simulated', isDark),
        ],
      ),
    );
  }

  Widget _buildMetricCard({
    required String title,
    required String value,
    required String subtitle,
    required IconData icon,
    required Color accentColor,
    required bool isDark,
  }) {
    final subtle = isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569);
    return MergeSemantics(
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: isDark ? const Color(0xFF071328) : Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: isDark ? const Color(0xFF142442) : const Color(0xFFE2E8F0),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(
                  child: Text(
                    title,
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.bold,
                      letterSpacing: 0.6,
                      color: subtle,
                    ),
                  ),
                ),
                ExcludeSemantics(child: Icon(icon, size: 16, color: accentColor)),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              value,
              style: TextStyle(
                fontSize: 17,
                fontWeight: FontWeight.w900,
                color: accentColor,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              subtitle,
              style: TextStyle(
                fontSize: 11,
                color: subtle,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildRailTile(String name, String latency, String health, bool isDark) {
    final badgeColor = isDark ? const Color(0xFF34D399) : const Color(0xFF047857);
    final blue = isDark ? const Color(0xFF38BDF8) : const Color(0xFF0A58CA);
    return MergeSemantics(
      child: Container(
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        decoration: BoxDecoration(
          color: isDark ? const Color(0xFF071328) : Colors.white,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(
            color: isDark ? const Color(0xFF142442) : const Color(0xFFE2E8F0),
          ),
        ),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Expanded(
              child: Row(
                children: [
                  ExcludeSemantics(
                    child: Container(
                      width: 6,
                      height: 6,
                      decoration: BoxDecoration(
                        color: badgeColor,
                        shape: BoxShape.circle,
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Flexible(
                    child: Text(
                      name,
                      style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                    ),
                  ),
                ],
              ),
            ),
            Row(
              children: [
                Text(
                  latency,
                  style: TextStyle(
                    fontSize: 11,
                    fontFamily: 'monospace',
                    color: blue,
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  health,
                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: badgeColor),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
