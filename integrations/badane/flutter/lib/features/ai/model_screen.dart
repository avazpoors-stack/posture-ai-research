import 'package:flutter/material.dart';

import '../../core/services/app_services.dart';
import '../../core/services/local_llm.dart';
import '../../core/services/model_manager.dart';

/// دانلود و **اجرای** مدل روی خود دستگاه — بدون مدل داخل APK.
///
/// جریان کار: دانلود (ادامه‌پذیر، با checksum) → بررسی → بارگذاری با MediaPipe
/// → تولید متن با همان فایل. اگر دستگاه پشتیبانی نکند (نسخهٔ اندروید پایین،
/// iOS، حافظهٔ کم) پیام صادقانه نشان داده می‌شود و اپ به متن آماده برمی‌گردد.
class ModelScreen extends StatefulWidget {
  const ModelScreen({super.key});

  @override
  State<ModelScreen> createState() => _ModelScreenState();
}

class _ModelScreenState extends State<ModelScreen> {
  late Future<List<ModelInfo>> _future;
  final Map<String, double> _progress = {};
  final Map<String, ModelStatus> _status = {};
  final Map<String, DownloadCancelToken> _tokens = {};
  final Set<String> _testing = <String>{};
  final Map<String, String> _lastTest = {};
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  Future<List<ModelInfo>> _load() async {
    final services = BadaneScope.of(context);
    final account = await services.account.loadAccount();
    final models = await services.models.list(token: account?.accessToken);
    for (final model in models) {
      _status[model.id] = await services.models.status(model);
    }
    return models;
  }

  Future<void> _download(ModelInfo model) async {
    final services = BadaneScope.of(context);
    final account = await services.account.loadAccount();
    final token = DownloadCancelToken();
    setState(() {
      _busy = true;
      _tokens[model.id] = token;
      _progress[model.id] = 0;
    });
    try {
      await services.models.download(
        model,
        token: account?.accessToken,
        cancel: token,
        onProgress: (value) {
          if (!mounted) return;
          setState(() => _progress[model.id] = value);
        },
      );
      final status = await services.models.status(model);
      if (mounted) {
        setState(() => _status[model.id] = status);
        _show('«${model.nameFa}» دانلود و بررسی شد.');
      }
    } on ModelException catch (error) {
      if (mounted) _show(error.messageFa);
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _progress.remove(model.id);
          _tokens.remove(model.id);
        });
      }
    }
  }

  /// بارگذاری مدل روی گوشی و یک تولید کوتاه — اثبات اجرا، نه ادعا.
  Future<void> _testOnDevice(ModelInfo model) async {
    final services = BadaneScope.of(context);
    setState(() => _testing.add(model.id));
    try {
      await services.llm.ensureLoaded(model);
      final raw = await services.llm.generate(
        'یک جملهٔ کوتاه فارسی دربارهٔ اهمیت گرم‌کردن پیش از تمرین بنویس.',
      );
      final rejection = guardCoachText(raw);
      if (!mounted) return;
      setState(() {
        _lastTest[model.id] = rejection == null
            ? cleanCoachText(raw)
            : 'مدل پاسخ داد ولی از بازبینی گذشت نکرد: $rejection';
      });
    } on LocalLlmException catch (error) {
      if (mounted) setState(() => _lastTest[model.id] = error.messageFa);
    } on Object catch (error) {
      if (mounted) {
        setState(() => _lastTest[model.id] = 'اجرای مدل ناموفق بود (${error.runtimeType}).');
      }
    } finally {
      if (mounted) setState(() => _testing.remove(model.id));
    }
  }

  Future<void> _delete(ModelInfo model) async {
    final services = BadaneScope.of(context);
    await services.models.delete(model);
    final status = await services.models.status(model);
    if (mounted) setState(() => _status[model.id] = status);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('مدل‌ها'),
        actions: [
          IconButton(
            tooltip: 'تازه‌سازی',
            onPressed: () => setState(() => _future = _load()),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: FutureBuilder<List<ModelInfo>>(
        future: _future,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snapshot.hasError) {
            return Center(child: Text('${snapshot.error}'));
          }
          final models = snapshot.data ?? const <ModelInfo>[];
          if (models.isEmpty) {
            return RefreshIndicator(
              onRefresh: () async => setState(() => _future = _load()),
              child: ListView(
                padding: const EdgeInsets.all(24),
                children: const [
                  SizedBox(height: 60),
                  Text(
                    'سرور فهرست مدلی برنگرداند.',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontWeight: FontWeight.bold),
                  ),
                  SizedBox(height: 8),
                  Text(
                    'یعنی یا پوشهٔ models کنار خودِ سرور پیدا نشده، یا manifest.json '
                    'خالی/معتبر نیست. فایل مدل .task را در server/models بگذار و '
                    'manifest.json را همان‌جا درست کن، بعد دوباره تازه کن.',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 12),
                  ),
                ],
              ),
            );
          }
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              const Text(
                'مدل‌ها بیرون از اپ نگه‌داری می‌شوند و فقط یک‌بار دانلود می‌شوند. '
                'دانلود نیمه‌کاره ادامه می‌یابد و فایل ناقص «آماده» گزارش نمی‌شود.\n'
                'مدل دانلودشده روی خود گوشی اجرا می‌شود؛ اجرا فقط برای فایل‌های '
                '.task روی اندروید ۷ به بالا فعال است و به حافظهٔ آزاد نیاز دارد.',
                style: TextStyle(fontSize: 12),
              ),
              const SizedBox(height: 12),
              for (final model in models) _card(model),
            ],
          );
        },
      ),
    );
  }

  Widget _card(ModelInfo model) {
    final status = _status[model.id] ?? ModelStatus.missing;
    final progress = _progress[model.id];
    final downloading = progress != null;

    final statusText = switch (status) {
      ModelStatus.ready => 'روی دستگاه آماده است',
      ModelStatus.partial => 'دانلود نیمه‌کاره',
      ModelStatus.missing => model.available ? 'دانلود نشده' : 'روی سرور نیست',
    };

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(model.nameFa, style: Theme.of(context).textTheme.titleMedium),
            if (model.descriptionFa.isNotEmpty)
              Text(model.descriptionFa, style: const TextStyle(fontSize: 12)),
            const SizedBox(height: 6),
            Text(
              '${formatBytesFa(model.sizeBytes)} • مجوز: ${model.license} • $statusText',
              style: const TextStyle(fontSize: 11),
            ),
            if (downloading) ...[
              const SizedBox(height: 8),
              LinearProgressIndicator(value: progress <= 0 ? null : progress),
              const SizedBox(height: 4),
              Text('${(progress * 100).toStringAsFixed(0)}٪',
                  style: const TextStyle(fontSize: 11)),
            ],
            const SizedBox(height: 8),
            Row(
              children: [
                if (downloading)
                  TextButton(
                    onPressed: () => _tokens[model.id]?.cancel(),
                    child: const Text('لغو'),
                  )
                else if (status == ModelStatus.ready) ...[
                  FilledButton.tonal(
                    onPressed: model.kind == 'llm' && !_testing.contains(model.id)
                        ? () => _testOnDevice(model)
                        : null,
                    child: _testing.contains(model.id)
                        ? const SizedBox(
                            height: 18,
                            width: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Text('آزمایش اجرا روی گوشی'),
                  ),
                  TextButton(
                    onPressed: () => _delete(model),
                    child: const Text('حذف از دستگاه'),
                  ),
                ]
                else
                  FilledButton.tonal(
                    onPressed: !model.available || _busy
                        ? null
                        : () => _download(model),
                    child: Text(
                      status == ModelStatus.partial ? 'ادامهٔ دانلود' : 'دانلود',
                    ),
                  ),
              ],
            ),
            if (_lastTest[model.id] != null) ...[
              const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  _lastTest[model.id]!,
                  style: const TextStyle(fontSize: 12, height: 1.7),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  void _show(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }
}
