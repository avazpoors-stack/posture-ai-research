import 'dart:async';
import 'dart:io';

import 'package:crypto/crypto.dart';

import 'remote_api.dart';
import 'storage.dart';

/// خطای دانلود مدل — پیام فارسی برای نمایش مستقیم.
class ModelException implements Exception {
  const ModelException(this.messageFa);

  final String messageFa;

  @override
  String toString() => messageFa;
}

class ModelInfo {
  const ModelInfo({
    required this.id,
    required this.nameFa,
    required this.kind,
    required this.license,
    required this.minRamMb,
    required this.descriptionFa,
    required this.available,
    required this.sizeBytes,
    required this.sha256,
    required this.downloadPath,
    this.fileName = '',
  });

  factory ModelInfo.fromJson(Map<String, dynamic> json) => ModelInfo(
        id: json['id'] as String,
        nameFa: json['name_fa'] as String? ?? '',
        kind: json['kind'] as String? ?? 'llm',
        license: json['license'] as String? ?? '',
        minRamMb: json['minRamMb'] as int? ?? 0,
        descriptionFa: json['descriptionFa'] as String? ?? '',
        available: json['available'] == true,
        sizeBytes: json['sizeBytes'] as int?,
        sha256: json['sha256'] as String?,
        downloadPath: json['downloadPath'] as String? ?? '',
        fileName: json['fileName'] as String? ?? '',
      );

  final String id;
  final String nameFa;
  final String kind;
  final String license;
  final int minRamMb;
  final String descriptionFa;
  final bool available;
  final int? sizeBytes;
  final String? sha256;
  final String downloadPath;

  /// نام فایل اصلی روی سرور — پسوند مهم است: MediaPipe فقط `.task` را می‌شناسد.
  final String fileName;
}

enum ModelStatus { missing, partial, ready }

/// دانلود و نگهداری مدل روی خود دستگاه.
///
/// - دانلود ادامه‌پذیر است (HTTP Range)؛
/// - حجم و SHA-256 پیش از «آماده» شدن بررسی می‌شوند؛
/// - فایل ناقص هرگز به‌عنوان مدل معتبر گزارش نمی‌شود؛
/// - هیچ مدلی داخل APK نیست.
class ModelManager {
  ModelManager({required this.api});

  final RemoteApi api;

  static const String _folder = 'models';

  bool get _canDownload => api is HttpRemoteApi;

  String get _baseUrl => _canDownload ? (api as HttpRemoteApi).baseUrl : '';

  Future<List<ModelInfo>> list({String? token}) async {
    try {
      final raw = await api.request('GET', '/models', token: token);
      if (raw is! List) return const <ModelInfo>[];
      return raw
          .whereType<Map>()
          .map((item) => ModelInfo.fromJson(item.cast<String, dynamic>()))
          .toList();
    } on ApiException catch (error) {
      throw ModelException(error.message);
    }
  }

  Future<Directory> _modelsDirectory() async {
    final root = await StorageChannel.getFilesDir();
    if (root == null || root.isEmpty) {
      throw const ModelException('مسیر ذخیره‌سازی اپ در دسترس نیست.');
    }
    final directory = Directory('$root/$_folder');
    if (!await directory.exists()) {
      await directory.create(recursive: true);
    }
    return directory;
  }

  Future<File> fileFor(ModelInfo model) async {
    final directory = await _modelsDirectory();
    final raw = model.fileName.trim().isEmpty ? '${model.id}.bin' : model.fileName.trim();
    // فقط نام فایل، بدون مسیر — تا سرور نتواند بیرون از پوشهٔ مدل بنویسد.
    final base = raw.replaceAll('\\', '/').split('/').last;
    final name = base.replaceAll(RegExp(r'[^A-Za-z0-9._-]'), '_');
    return File('${directory.path}/$name');
  }

  Future<ModelStatus> status(ModelInfo model) async {
    final file = await fileFor(model);
    if (await file.exists()) {
      if (model.sizeBytes == null || await file.length() == model.sizeBytes) {
        return ModelStatus.ready;
      }
    }
    final partial = File('${file.path}.part');
    if (await partial.exists()) return ModelStatus.partial;
    return ModelStatus.missing;
  }

  Future<void> delete(ModelInfo model) async {
    final file = await fileFor(model);
    for (final candidate in [file, File('${file.path}.part')]) {
      if (await candidate.exists()) await candidate.delete();
    }
  }

  /// دانلود (یا ادامهٔ دانلود) و بررسی checksum.
  Future<void> download(
    ModelInfo model, {
    String? token,
    void Function(double progress)? onProgress,
    DownloadCancelToken? cancel,
  }) async {
    if (!_canDownload || _baseUrl.isEmpty) {
      throw const ModelException('سرور دانلود تنظیم نشده است.');
    }
    if (!model.available || model.downloadPath.isEmpty) {
      throw const ModelException('این مدل هنوز روی سرور قرار نگرفته است.');
    }

    final file = await fileFor(model);
    if (await status(model) == ModelStatus.ready) return;

    final partial = File('${file.path}.part');
    var start = await partial.exists() ? await partial.length() : 0;

    final client = HttpClient()..connectionTimeout = const Duration(seconds: 20);
    try {
      final request = await client.getUrl(Uri.parse('$_baseUrl${model.downloadPath}'));
      if (token != null && token.isNotEmpty) {
        request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
      }
      if (start > 0) {
        request.headers.set(HttpHeaders.rangeHeader, 'bytes=$start-');
      }
      final response = await request.close();
      if (response.statusCode != 200 && response.statusCode != 206) {
        throw ModelException('دانلود مدل ناموفق بود (${response.statusCode}).');
      }
      if (response.statusCode == 200) {
        start = 0;
        if (await partial.exists()) await partial.delete();
      }

      final sink = partial.openWrite(mode: FileMode.append);
      var received = start;
      final total = model.sizeBytes ?? (start + response.contentLength);

      await for (final chunk in response) {
        if (cancel?.isCancelled ?? false) break;
        sink.add(chunk);
        received += chunk.length;
        if (total > 0) onProgress?.call(received / total);
      }
      await sink.flush();
      await sink.close();

      if (cancel?.isCancelled ?? false) {
        throw const ModelException('دانلود لغو شد.');
      }
      if (model.sizeBytes != null && received != model.sizeBytes) {
        throw const ModelException('فایل مدل کامل دانلود نشد؛ دوباره تلاش کن.');
      }
      if (model.sha256 != null && model.sha256!.isNotEmpty) {
        final digest = await sha256.bind(partial.openRead()).first;
        if (digest.toString() != model.sha256) {
          await partial.delete();
          throw const ModelException('فایل مدل سالم نیست (checksum مطابق نیست).');
        }
      }
      if (await file.exists()) await file.delete();
      await partial.rename(file.path);
      onProgress?.call(1);
    } on SocketException {
      throw const ModelException('اتصال قطع شد؛ دانلود نیمه‌کاره ذخیره شد و بعد ادامه می‌یابد.');
    } finally {
      client.close(force: true);
    }
  }
}

class DownloadCancelToken {
  bool _cancelled = false;

  bool get isCancelled => _cancelled;

  void cancel() => _cancelled = true;
}

/// حجم فایل برای نمایش فارسی.
String formatBytesFa(int? bytes) {
  if (bytes == null) return '—';
  const units = ['بایت', 'کیلوبایت', 'مگابایت', 'گیگابایت'];
  var value = bytes.toDouble();
  var unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  final text = value >= 100 || unit == 0 ? value.toStringAsFixed(0) : value.toStringAsFixed(1);
  return '$text ${units[unit]}';
}
