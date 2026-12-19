import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../core/services/app_services.dart';
import '../../core/services/coach_service.dart';
import '../../core/services/storage.dart';

/// ارزیابی پاسچر از یک تا سه عکس.
///
/// - سه نما: روبه‌رو، پشت، نیم‌رخ؛ هر کدام اختیاری؛
/// - با یک عکس فقط شاخص‌های همان نما ساخته می‌شوند و بقیه «ارزیابی‌نشده» می‌مانند؛
/// - عکس فقط برای تحلیل ارسال می‌شود و روی سرور ذخیره نمی‌شود؛
/// - هیچ جملهٔ تشخیصی در این صفحه نیست.
class PostureScreen extends StatefulWidget {
  const PostureScreen({super.key});

  @override
  State<PostureScreen> createState() => _PostureScreenState();
}

class _PostureScreenState extends State<PostureScreen> {
  static const _slots = <(String, String)>[
    ('front', 'روبه‌رو'),
    ('back', 'پشت'),
    ('side', 'نیم‌رخ'),
  ];

  static const _statusFa = <String, String>{
    'EVALUATED': 'اندازه‌گیری شد',
    'NOT_EVALUABLE': 'قابل ارزیابی نیست',
    'LOW_CONFIDENCE': 'اطمینان پایین',
    'INSUFFICIENT_VISIBILITY': 'نقاط بدن کافی دیده نشد',
    'UNSUPPORTED_VIEW': 'این نما فرستاده نشده',
    'PROCESSING_FAILED': 'پردازش نشد',
  };

  final Map<String, List<int>> _images = {};
  Map<String, dynamic>? _report;
  bool _busy = false;

  @override
  Widget build(BuildContext context) {
    final report = _report;
    return Scaffold(
      appBar: AppBar(title: const Text('ارزیابی پاسچر')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text(
            'برای هر نما یک عکس تمام‌قد، ایستاده و با نور کافی بگیر. '
            'با یک عکس هم نتیجهٔ تقریبی می‌گیری؛ شاخص‌هایی که قابل ارزیابی نباشند '
            'با دلیل گزارش می‌شوند، نه با عدد.',
            style: TextStyle(fontSize: 12),
          ),
          const SizedBox(height: 12),
          for (final slot in _slots) _slotCard(slot.$1, slot.$2),
          const SizedBox(height: 8),
          FilledButton(
            onPressed: _busy || _images.isEmpty ? null : _analyze,
            child: _busy
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Text('تحلیل عکس‌ها'),
          ),
          if (report != null) ...[
            const SizedBox(height: 16),
            ..._result(report),
          ],
          const SizedBox(height: 12),
          Text(
            (report?['notice_fa'] as String?) ??
                'این گزارش ارزیابی پژوهشی است و ابزار تشخیص پزشکی نیست.',
            style: const TextStyle(fontSize: 11),
          ),
        ],
      ),
    );
  }

  Widget _slotCard(String key, String label) {
    final bytes = _images[key];
    return Card(
      child: ListTile(
        leading: bytes == null
            ? const Icon(Icons.add_a_photo_outlined)
            : ClipRRect(
                borderRadius: BorderRadius.circular(6),
                child: Image.memory(
                  Uint8List.fromList(bytes),
                  width: 48,
                  height: 48,
                  fit: BoxFit.cover,
                ),
              ),
        title: Text(label),
        subtitle: Text(bytes == null ? 'عکسی انتخاب نشده' : 'انتخاب شد'),
        trailing: bytes == null
            ? null
            : IconButton(
                icon: const Icon(Icons.close),
                onPressed: () => setState(() => _images.remove(key)),
              ),
        onTap: () => _pick(key),
      ),
    );
  }

  List<Widget> _result(Map<String, dynamic> report) {
    final metrics = (report['metrics'] as List?) ?? const [];
    final rows = metrics.whereType<Map>().where((item) {
      final views = item['source_views'];
      return views is List && views.isNotEmpty;
    }).toList();

    return [
      Text(
        (report['summary_fa'] as String?) ?? '',
        style: Theme.of(context).textTheme.titleMedium,
      ),
      const SizedBox(height: 8),
      for (final row in rows) _metricTile(row.cast<String, dynamic>()),
      if (report['coach_supported'] != true && report['coach_note_fa'] is String)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            report['coach_note_fa'] as String,
            style: const TextStyle(fontSize: 12),
          ),
        ),
      if (report['conflicts'] is List && (report['conflicts'] as List).isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            (report['conflicts'] as List)
                .whereType<Map>()
                .map((item) => '${item['note_fa'] ?? ''}')
                .join('\n'),
            style: const TextStyle(fontSize: 12),
          ),
        ),
    ];
  }

  Widget _metricTile(Map<String, dynamic> metric) {
    final status = '${metric['status'] ?? ''}';
    final value = metric['value'];
    final unit = switch ('${metric['unit'] ?? ''}') {
      'degrees' => 'درجه',
      'ratio' => 'نسبت',
      _ => '',
    };
    final valueText = value is num
        ? '${value.toStringAsFixed(1)} $unit'
        : 'بدون عدد';
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      title: Text('${metric['name_fa'] ?? metric['metric_id'] ?? ''}'),
      subtitle: Text(
        '${_statusFa[status] ?? status} • $valueText',
        style: const TextStyle(fontSize: 12),
      ),
      trailing: Text(
        ((metric['source_views'] as List?) ?? const [])
            .map((view) => switch ('$view') {
                  'front' => 'جلو',
                  'back' => 'پشت',
                  'side' => 'نیم‌رخ',
                  _ => '$view',
                })
            .join('، '),
        style: const TextStyle(fontSize: 11),
      ),
    );
  }

  Future<void> _pick(String key) async {
    final picked = await StorageChannel.pickImage();
    if (picked == null || picked.bytes.isEmpty) return;
    setState(() => _images[key] = picked.bytes);
  }

  Future<void> _analyze() async {
    final services = BadaneScope.of(context);
    setState(() => _busy = true);
    try {
      final account = await services.account.loadAccount();
      if (account == null || account.accessToken.isEmpty) {
        _show('برای ارسال عکس باید وارد حساب شوی.');
        return;
      }
      final images = <String, String>{
        for (final entry in _images.entries) entry.key: base64Encode(entry.value),
      };
      final report = await services.coach.analyzePosture(
        accessToken: account.accessToken,
        images: images,
      );
      if (!mounted) return;
      setState(() => _report = report);
    } on CoachException catch (error) {
      if (mounted) _show(error.messageFa);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _show(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }
}
