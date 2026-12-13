import 'package:flutter/material.dart';

import '../../core/services/app_services.dart';
import '../../core/services/model_manager.dart';

/// دانلود مدل روی خود دستگاه — بدون مدل داخل APK.
///
/// فعلاً برای آماده‌سازی مدل محلی است؛ تا زمانی که استنتاج روی دستگاه فعال
/// نشده، این صفحه فقط دانلود/بررسی/حذف را انجام می‌دهد و ادعای دیگری ندارد.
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
      if (mounted) _show('«${model.nameFa}» دانلود و بررسی شد.');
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

  Future<void> _delete(ModelInfo model) async {
    final services = BadaneScope.of(context);
    await services.models.delete(model);
    final status = await services.models.status(model);
    if (mounted) setState(() => _status[model.id] = status);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('مدل‌ها')),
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
            return const Center(child: Text('هنوز مدلی روی سرور منتشر نشده است.'));
          }
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              const Text(
                'مدل‌ها بیرون از اپ نگه‌داری می‌شوند و فقط یک‌بار دانلود می‌شوند. '
                'دانلود نیمه‌کاره ادامه می‌یابد و فایل ناقص «آماده» گزارش نمی‌شود.',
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
                else if (status == ModelStatus.ready)
                  TextButton(
                    onPressed: () => _delete(model),
                    child: const Text('حذف از دستگاه'),
                  )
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
