import 'package:flutter/material.dart';

class RailsScreen extends StatefulWidget {
  const RailsScreen({Key? key}) : super(key: key);

  @override
  State<RailsScreen> createState() => _RailsScreenState();
}

class _RailsScreenState extends State<RailsScreen> {
  String _selectedRail = 'juspay';
  bool _isSimulating = false;
  String? _simulationResult;

  final List<Map<String, dynamic>> _rails = [
    {
      'id': 'juspay',
      'name': 'Juspay HyperSDK',
      'tag': '18.4ms Switch',
      'desc': 'Smart dynamic retry orchestrator with 18 bank radar routes.',
      'icon': Icons.swap_horiz,
      'color': Color(0xFF0C6CF2),
    },
    {
      'id': 'phonepe',
      'name': 'PhonePe UPI 2.0',
      'tag': 'UPI Intent (Sim)',
      'desc': 'Deep-linked 1-click fallback UPI intent QR links for soft declines.',
      'icon': Icons.qr_code_2,
      'color': Color(0xFFA78BFA),
      'lightColor': Color(0xFF6D28D9),
    },
    {
      'id': 'cred',
      'name': 'CRED Pay',
      'tag': 'High-Ticket (Sim)',
      'desc': 'Optimized for ₹50,000+ high-ticket invoice settlements.',
      'icon': Icons.credit_card,
      'color': Color(0xFF38BDF8),
      'lightColor': Color(0xFF0369A1),
    },
    {
      'id': 'cashfree',
      'name': 'Cashfree Auto-Collect',
      'tag': 'B2B Payouts (Sim)',
      'desc': 'Virtual accounts and instant auto-collect settlement webhook locks.',
      'icon': Icons.account_balance_wallet,
      'color': Color(0xFF34D399),
      'lightColor': Color(0xFF047857),
    },
    {
      'id': 'razorpay',
      'name': 'Razorpay Core Adapter',
      'tag': 'Sandbox Core',
      'desc': 'Primary sandbox/webhook adapter with zero-trust token vault.',
      'icon': Icons.bolt,
      'color': Color(0xFF38BDF8),
      'lightColor': Color(0xFF0369A1),
    },
    {
      'id': 'stripe',
      'name': 'Stripe Global Forex',
      'tag': 'Cross-Border (Sim)',
      'desc': 'Multi-currency international card token recurring subscriptions.',
      'icon': Icons.public,
      'color': Color(0xFF818CF8),
      'lightColor': Color(0xFF4338CA),
    },
  ];

  void _simulateRecovery(String railId) {
    setState(() {
      _isSimulating = true;
      _simulationResult = null;
    });

    Future.delayed(const Duration(milliseconds: 600), () {
      if (!mounted) return;
      setState(() {
        _isSimulating = false;
        _simulationResult = 'SIMULATED 200 OK • Routed via ${railId.toUpperCase()} adapter in 18.2ms (NO_DOUBLE_DEBIT).';
      });
    });
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;

    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            header: true,
            child: const Text(
              'Multi-Rail Gateway Switcher',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w900),
            ),
          ),
          const SizedBox(height: 4),
          Text(
            'Select and benchmark simulated recovery adapters across payment rails.',
            style: TextStyle(
              fontSize: 12,
              color: isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569),
            ),
          ),
          const SizedBox(height: 16),

          // Rail Cards List
          ListView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: _rails.length,
            itemBuilder: (context, index) {
              final rail = _rails[index];
              final isSelected = _selectedRail == rail['id'];
              final Color iconColor = isDark
                  ? (rail['color'] as Color)
                  : ((rail['lightColor'] as Color?) ?? const Color(0xFF0A58CA));
              final Color tagTextColor = isDark ? const Color(0xFF60A5FA) : const Color(0xFF0A58CA);

              return Semantics(
                button: true,
                selected: isSelected,
                label: '${rail['name']}, ${rail['tag']}${isSelected ? ', selected' : ''}',
                excludeSemantics: true,
                child: Material(
                  color: Colors.transparent,
                  child: InkWell(
                    borderRadius: BorderRadius.circular(16),
                    onTap: () {
                      setState(() => _selectedRail = rail['id']);
                      _simulateRecovery(rail['id']);
                    },
                    child: Container(
                      margin: const EdgeInsets.only(bottom: 12),
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: isDark ? const Color(0xFF071328) : Colors.white,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(
                          color: isSelected
                              ? tagTextColor
                              : (isDark ? const Color(0xFF142442) : const Color(0xFFE2E8F0)),
                          width: isSelected ? 2 : 1,
                        ),
                        boxShadow: isSelected
                            ? [
                                BoxShadow(
                                  color: tagTextColor.withOpacity(0.15),
                                  blurRadius: 10,
                                  offset: const Offset(0, 4),
                                ),
                              ]
                            : null,
                      ),
                      child: Row(
                        children: [
                          Container(
                            padding: const EdgeInsets.all(10),
                            decoration: BoxDecoration(
                              color: iconColor.withOpacity(0.15),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Icon(rail['icon'] as IconData, color: iconColor, size: 22),
                          ),
                          const SizedBox(width: 14),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Row(
                                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                  children: [
                                    Flexible(
                                      child: Text(
                                        rail['name'],
                                        style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
                                      ),
                                    ),
                                    const SizedBox(width: 6),
                                    Container(
                                      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                      decoration: BoxDecoration(
                                        color: tagTextColor.withOpacity(0.12),
                                        borderRadius: BorderRadius.circular(6),
                                      ),
                                      child: Text(
                                        isSelected ? '${rail['tag']} • Selected' : rail['tag'],
                                        style: TextStyle(
                                          fontSize: 10,
                                          fontWeight: FontWeight.bold,
                                          color: tagTextColor,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  rail['desc'],
                                  style: TextStyle(
                                    fontSize: 11,
                                    color: isDark ? const Color(0xFF94A3B8) : const Color(0xFF475569),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              );
            },
          ),

          if (_isSimulating || _simulationResult != null) ...[
            const SizedBox(height: 12),
            Semantics(
              liveRegion: true,
              child: Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: isDark ? const Color(0xFF030712) : const Color(0xFFE0F2FE),
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(
                    color: isDark ? const Color(0xFF1E293B) : const Color(0xFFBAE6FD),
                  ),
                ),
                child: Row(
                  children: [
                    if (_isSimulating)
                      const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    else
                      Icon(
                        Icons.check_circle,
                        color: isDark ? const Color(0xFF34D399) : const Color(0xFF047857),
                        size: 18,
                      ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        _isSimulating
                            ? 'Dispatching simulated recovery contract via ${_selectedRail.toUpperCase()}...'
                            : _simulationResult!,
                        style: TextStyle(
                          fontSize: 11,
                          fontFamily: 'monospace',
                          color: isDark ? const Color(0xFF38BDF8) : const Color(0xFF0C4A6E),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
