import 'package:flutter/material.dart';

class VoiceScreen extends StatefulWidget {
  const VoiceScreen({Key? key}) : super(key: key);

  @override
  State<VoiceScreen> createState() => _VoiceScreenState();
}

class _VoiceScreenState extends State<VoiceScreen> {
  String _selectedLang = 'telugu';
  bool _isPlaying = false;

  final Map<String, Map<String, String>> _dialogues = {
    'telugu': {
      'title': 'Telugu (తెలుగు)',
      'audioTag': 'te-IN Neural Synthesis',
      'transcript': '"నమస్కారం అండి, మీ ₹85,000 ఇన్‌వాయిస్ చెల్లింపులో GSTIN సరిపోలకపోవడం వల్ల హోల్డ్ అయింది. మేము సరిదిద్దిన ఇన్‌వాయిస్‌ను వాట్సాప్ లింక్ ద్వారా పంపించాము..."',
      'intent': 'GSTIN Mutation Proposed -> PTP Calendar Locked (19th Sept)',
      'fsmState': 'STATE_PTP_CONFIRMED',
    },
    'hindi': {
      'title': 'Hindi (हिंदी)',
      'audioTag': 'hi-IN Neural Synthesis',
      'transcript': '"नमस्ते, आपके ₹42,500 के भुगतान में HDFC स्विच टाइमआउट हुआ था। हमारी AI प्रणाली ने 0.23ms में वैकल्पिक UPI रेल तैयार की है..."',
      'intent': 'Switch Timeout Fallback -> UPI Dynamic QR Auto-Dispatched',
      'fsmState': 'STATE_RETRY_ROUTED',
    },
    'english': {
      'title': 'English (en-IN)',
      'audioTag': 'en-IN Enterprise Tone',
      'transcript': '"Hello CFO, your ₹1,20,000 bulk mandate experienced a soft decline. We have scheduled an optimal Weibull retry window for 11:30 AM."',
      'intent': 'Mandate Churn Avoidance -> Optimal Survival Window Scheduled',
      'fsmState': 'STATE_WINDOW_OPTIMIZED',
    },
  };

  void _togglePlay() {
    setState(() {
      _isPlaying = !_isPlaying;
    });
    if (_isPlaying) {
      Future.delayed(const Duration(seconds: 4), () {
        if (mounted) {
          setState(() {
            _isPlaying = false;
          });
        }
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final dialogue = _dialogues[_selectedLang]!;
    final purple = isDark ? const Color(0xFFA78BFA) : const Color(0xFF6D28D9);
    final emerald = isDark ? const Color(0xFF34D399) : const Color(0xFF047857);
    final blue = isDark ? const Color(0xFF60A5FA) : const Color(0xFF0A58CA);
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
                    'Voice AI Studio',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w900),
                  ),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: purple.withOpacity(0.15),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: purple.withOpacity(0.3)),
                ),
                child: Text(
                  '180ms Simulated Turn',
                  style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: purple),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            'Simulated trilingual B2B invoice dispute negotiation and PTP calendar booking.',
            style: TextStyle(
              fontSize: 12,
              color: subtle,
            ),
          ),
          const SizedBox(height: 16),

          // Language Selector Tabs
          Row(
            children: ['telugu', 'hindi', 'english'].map((lang) {
              final isSelected = _selectedLang == lang;
              return Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 3),
                  child: Semantics(
                    selected: isSelected,
                    child: ElevatedButton(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: isSelected
                            ? const Color(0xFF6D28D9)
                            : (isDark ? const Color(0xFF071328) : Colors.white),
                        foregroundColor: isSelected
                            ? Colors.white
                            : (isDark ? Colors.grey[200] : const Color(0xFF1E293B)),
                        minimumSize: const Size(48, 44),
                        elevation: isSelected ? 2 : 0,
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(10),
                          side: BorderSide(
                            color: isSelected
                                ? purple
                                : (isDark ? const Color(0xFF142442) : const Color(0xFFE2E8F0)),
                          ),
                        ),
                        padding: const EdgeInsets.symmetric(vertical: 10),
                      ),
                      onPressed: () {
                        setState(() {
                          _selectedLang = lang;
                          _isPlaying = false;
                        });
                      },
                      child: Text(
                        _dialogues[lang]!['title']!,
                        style: const TextStyle(fontSize: 11, fontWeight: FontWeight.bold),
                      ),
                    ),
                  ),
                ),
              );
            }).toList(),
          ),

          const SizedBox(height: 16),

          // Voice Player Visualizer Card
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(
              color: isDark ? const Color(0xFF071328) : Colors.white,
              borderRadius: BorderRadius.circular(20),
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
                          CircleAvatar(
                            radius: 24,
                            backgroundColor: purple.withOpacity(0.15),
                            child: IconButton(
                              constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                              icon: Icon(
                                _isPlaying ? Icons.pause : Icons.play_arrow,
                                color: purple,
                                size: 22,
                              ),
                              tooltip: _isPlaying ? 'Pause synthetic voice' : 'Play synthetic voice',
                              onPressed: _togglePlay,
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  dialogue['audioTag']!,
                                  style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                                ),
                                Semantics(
                                  liveRegion: true,
                                  child: Text(
                                    _isPlaying ? 'Playing simulated synthetic audio...' : 'Tap play to preview transcript',
                                    style: TextStyle(
                                      fontSize: 11,
                                      color: subtle,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (_isPlaying)
                      ExcludeSemantics(
                        child: Row(
                          children: List.generate(5, (i) {
                            return Container(
                              margin: const EdgeInsets.symmetric(horizontal: 1.5),
                              width: 3,
                              height: 8.0 + (i % 3) * 6,
                              decoration: BoxDecoration(
                                color: purple,
                                borderRadius: BorderRadius.circular(2),
                              ),
                            );
                          }),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 16),

                // Transcript
                Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: purple.withOpacity(0.08),
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: purple.withOpacity(0.2)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'SIMULATED SPEECH STREAM',
                        style: TextStyle(
                          fontSize: 10,
                          fontWeight: FontWeight.bold,
                          letterSpacing: 0.8,
                          color: purple,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        dialogue['transcript']!,
                        style: const TextStyle(fontSize: 13, height: 1.4, fontWeight: FontWeight.w600),
                      ),
                    ],
                  ),
                ),

                const SizedBox(height: 12),

                // Extracted Intent
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'EXTRACTED INTENT & COMMITMENT',
                            style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: subtle),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            dialogue['intent']!,
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.bold,
                              color: emerald,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                      decoration: BoxDecoration(
                        color: blue.withOpacity(0.12),
                        borderRadius: BorderRadius.circular(6),
                      ),
                      child: Text(
                        dialogue['fsmState']!,
                        style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: blue),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
