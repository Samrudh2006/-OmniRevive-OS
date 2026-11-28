import 'package:flutter/material.dart';

class CedarScreen extends StatelessWidget {
  const CedarScreen({Key? key}) : super(key: key);

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final emerald = isDark ? const Color(0xFF34D399) : const Color(0xFF047857);
    final blue = isDark ? const Color(0xFF60A5FA) : const Color(0xFF0A58CA);
    final purple = isDark ? const Color(0xFFA78BFA) : const Color(0xFF6D28D9);
    final subtle = isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569);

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
                    'AWS Cedar Policy Engine',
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
                  'cedarpy Rust Engine',
                  style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: emerald),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            'Deterministic Cedar Rust policy runtime enforcing RBI, TRAI, and CFO approval invariants.',
            style: TextStyle(
              fontSize: 12,
              color: subtle,
            ),
          ),
          const SizedBox(height: 16),

          // Policy Card 1: TRAI Quiet Hours
          _buildPolicyCard(
            title: 'POL-01: TRAI Quiet Hours Enforcer',
            rule: 'forbid(principal, action == Action::"DispatchVoiceCall", resource) when { context.hour_ist >= 21 || context.hour_ist < 9 };',
            status: 'ACTIVE • RULE ENFORCED',
            statusColor: emerald,
            isDark: isDark,
          ),

          // Policy Card 2: CFO High-Value Gate
          _buildPolicyCard(
            title: 'POL-02: CFO Dual-Key High-Ticket Gate',
            rule: 'forbid(principal, action == Action::"ApproveCFOMutation", resource) when { context.amount_inr > 50000 && !principal.has_cfo_dual_key };',
            status: 'GUARDED • ₹50k+ THRESHOLD',
            statusColor: blue,
            isDark: isDark,
          ),

          // Policy Card 3: Max Retry Clamp
          _buildPolicyCard(
            title: 'POL-03: Max Retry Limit Boundary',
            rule: 'forbid(principal, action == Action::"ExecuteRetry", resource) when { context.retry_attempt >= 3 };',
            status: 'ACTIVE • BOUNDARY GUARDED',
            statusColor: purple,
            isDark: isDark,
          ),
        ],
      ),
    );
  }

  Widget _buildPolicyCard({
    required String title,
    required String rule,
    required String status,
    required Color statusColor,
    required bool isDark,
  }) {
    return Container(
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: isDark ? const Color(0xFF071328) : Colors.white,
        borderRadius: BorderRadius.circular(16),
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
                child: Text(
                  title,
                  style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                ),
              ),
              const SizedBox(width: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: statusColor.withOpacity(0.12),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text(
                  status,
                  style: TextStyle(fontSize: 9.5, fontWeight: FontWeight.bold, color: statusColor),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: isDark ? const Color(0xFF030712) : const Color(0xFFF1F5F9),
              borderRadius: BorderRadius.circular(10),
              border: Border.all(
                color: isDark ? const Color(0xFF1E293B) : const Color(0xFFE2E8F0),
              ),
            ),
            child: Text(
              rule,
              style: TextStyle(
                fontFamily: 'monospace',
                fontSize: 10.5,
                color: isDark ? const Color(0xFF38BDF8) : const Color(0xFF0F172A),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
