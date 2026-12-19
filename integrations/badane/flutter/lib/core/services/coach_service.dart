import 'dart:convert';

import '../models/models.dart';
import 'remote_api.dart';
import 'storage.dart';

/// خطای قابل نمایش مربی — پیام فارسی از سرور می‌آید.
class CoachException implements Exception {
  const CoachException(this.messageFa, {this.code});

  final String messageFa;
  final String? code;

  @override
  String toString() => messageFa;
}

/// نتیجهٔ ساخت برنامه.
///
/// `withheld` یک نتیجهٔ معتبر است، نه خطا: برنامه‌ای صادر نشده و دلیل فارسی
/// دارد. در این حالت [program] خالی است و UI فقط دلیل و راهنمای اقدام را
/// نشان می‌دهد.
class CoachResult {
  const CoachResult({
    required this.status,
    required this.program,
    required this.noticeFa,
    required this.withheldReasonsFa,
    required this.withheldActionsFa,
    required this.summaryFa,
    required this.correctiveFa,
  });

  final String status;
  final WorkoutProgram? program;
  final String noticeFa;
  final List<String> withheldReasonsFa;
  final List<String> withheldActionsFa;
  final String summaryFa;

  /// سطرهای «ناهنجاری → حرکت اصلاحی» برای اهداف سلامت/اصلاحی.
  /// وقتی گزارش پاسچر داده نشده باشد خالی است — هیچ حرکت اصلاحی از هوا ساخته نمی‌شود.
  final List<String> correctiveFa;

  bool get isWithheld => status == 'withheld_for_safety';
  bool get isReady => status == 'ready' && program != null;
}

/// کلاینت مربی — تنها راه ارتباط UI با `/api/v1/coach/*`.
///
/// قواعد:
/// - برنامهٔ آماده در حافظهٔ محلی ذخیره می‌شود تا اجرای تمرین آفلاین بماند؛
/// - برنامهٔ withheld هرگز ذخیره نمی‌شود (چیزی برای اجرا وجود ندارد)؛
/// - هیچ دادهٔ شخصی جز همان پروفایل ارسالی نگه‌داری نمی‌شود.
class CoachService {
  CoachService({required this.api, required this.store});

  final RemoteApi api;
  final KeyValueStore store;

  static const String cacheKey = 'badane_coach_program.json';

  /// آخرین گزارش پاسچری که سرور آن را برای مربی قابل‌استفاده دانسته است.
  static const String postureKey = 'badane_posture_report.json';

  /// گزینه‌های فرم؛ سرور برچسب‌های فارسی را می‌دهد.
  Future<Map<String, dynamic>> options() async {
    try {
      return _asMap(await api.request('GET', '/coach/options'));
    } on ApiException catch (error) {
      throw CoachException(error.message, code: 'http_${error.statusCode}');
    }
  }

  /// ساخت برنامه برای پروفایل داده‌شده.
  Future<CoachResult> generate({
    required String accessToken,
    required Map<String, Object?> profile,
    Map<String, Object?>? posture,
  }) async {
    final attached = posture ?? await loadPosture();
    final body = <String, Object?>{
      'profile': profile,
      'format': 'badane',
      if (attached != null) 'posture': attached,
    };
    try {
      final response = _asMap(
        await api.request('POST', '/coach/program', body: body, token: accessToken),
      );
      final result = _parse(response);
      if (result.isReady) {
        await store.write(cacheKey, jsonEncode(response));
      } else {
        await store.remove(cacheKey);
      }
      return result;
    } on ApiException catch (error) {
      throw CoachException(error.message, code: 'http_${error.statusCode}');
    }
  }

  /// ارسال یک تا سه عکس به سرویس پاسچر و نگه‌داشتن نتیجه‌ای که مربی می‌تواند
  /// استفاده کند.
  Future<Map<String, dynamic>> analyzePosture({
    required String accessToken,
    required Map<String, String> images,
  }) async {
    try {
      final response = _asMap(
        await api.request(
          'POST',
          '/posture/reports',
          body: <String, Object?>{'images': images},
          token: accessToken,
        ),
      );
      final coachPosture = response['coach_posture'];
      if (coachPosture is Map) {
        await store.write(postureKey, jsonEncode(_asMap(coachPosture)));
      } else {
        await store.remove(postureKey);
      }
      return response;
    } on ApiException catch (error) {
      throw CoachException(error.message, code: 'http_${error.statusCode}');
    }
  }

  /// گزارش پاسچر ذخیره‌شده؛ اگر مربی نتوانسته باشد از آن استفاده کند، `null`.
  Future<Map<String, dynamic>?> loadPosture() async {
    final raw = await store.read(postureKey);
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw);
      return decoded is Map ? _asMap(decoded) : null;
    } catch (_) {
      return null;
    }
  }

  Future<void> clearPosture() => store.remove(postureKey);

  /// برنامهٔ ذخیره‌شده (اگر هنوز معتبر باشد) برای شروع آفلاین.
  Future<CoachResult?> loadCached() async {
    final raw = await store.read(cacheKey);
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return null;
      final result = _parse(_asMap(decoded));
      return result.isReady ? result : null;
    } catch (_) {
      // دادهٔ خراب → نادیده بگیر، هرگز کرش نکن.
      return null;
    }
  }

  Future<void> clearCache() => store.remove(cacheKey);

  CoachResult _parse(Map<String, dynamic> map) {
    final status = (map['status'] as String?) ?? 'ready';
    final notice = (map['notice_fa'] as String?) ?? '';
    final programMap = map['program'] is Map ? _asMap(map['program']) : null;
    final coach = programMap != null && programMap['coach'] is Map
        ? _asMap(programMap['coach'])
        : const <String, dynamic>{};

    final reasons = _strings(coach['withheldReasonsFa']);
    final actions = _strings(coach['withheldActionsFa']);

    if (status == 'withheld_for_safety') {
      return CoachResult(
        status: status,
        program: null,
        noticeFa: notice,
        withheldReasonsFa: reasons,
        withheldActionsFa: actions,
        summaryFa: '',
        correctiveFa: const [],
      );
    }

    if (programMap == null) {
      throw const CoachException('پاسخ سرور برنامه‌ای نداشت.');
    }

    return CoachResult(
      status: status,
      program: WorkoutProgram.fromJson(programMap),
      noticeFa: notice.isEmpty ? (coach['noticeFa'] as String? ?? '') : notice,
      withheldReasonsFa: reasons,
      withheldActionsFa: actions,
      summaryFa: (coach['notesFa'] is List) ? _strings(coach['notesFa']).join(' ') : '',
      correctiveFa: _strings(coach['correctiveFa']),
    );
  }

  static Map<String, dynamic> _asMap(dynamic value) {
    if (value is Map<String, dynamic>) return value;
    if (value is Map) return value.cast<String, dynamic>();
    throw const CoachException('پاسخ سرور قابل خواندن نبود.');
  }

  static List<String> _strings(dynamic value) {
    if (value is List) {
      return value.map((item) => '$item'.trim()).where((item) => item.isNotEmpty).toList();
    }
    return const <String>[];
  }
}
