import 'dart:async';

import 'package:flutter/services.dart';

import '../models/models.dart';
import 'model_manager.dart';

/// خطای اجرای مدل روی دستگاه — پیام فارسی برای نمایش مستقیم.
class LocalLlmException implements Exception {
  const LocalLlmException(this.messageFa);

  final String messageFa;

  @override
  String toString() => messageFa;
}

/// منبع متن مربی: نوشتهٔ مدل روی گوشی، یا متن آمادهٔ قطعی.
enum NarrationSource { device, template }

/// نتیجهٔ «توضیح مربی».
///
/// [reasonFa] فقط وقتی پر می‌شود که به متن آماده برگشتیم؛ همان دلیل به کاربر
/// نشان داده می‌شود تا هیچ‌وقت خروجی الگو به‌جای خروجی مدل جا زده نشود.
class CoachNarration {
  const CoachNarration({
    required this.text,
    required this.source,
    this.reasonFa = '',
  });

  final String text;
  final NarrationSource source;
  final String reasonFa;

  bool get fromDevice => source == NarrationSource.device;
}

const Map<String, String> _levelFa = {
  'beginner': 'مبتدی',
  'intermediate': 'متوسط',
  'advanced': 'پیشرفته',
};

const Map<String, String> _locationFa = {
  'home': 'خانه',
  'gym': 'باشگاه',
  'outdoor': 'فضای باز',
};

const Map<String, String> _focusFa = {
  'hypertrophy': 'افزایش حجم عضلانی',
  'strength': 'افزایش قدرت',
  'fat_loss': 'کاهش چربی با حفظ عضله',
  'general_fitness': 'تناسب اندام عمومی',
  'posture': 'کیفیت الگوی حرکت',
};

String _fa(Map<String, String> table, String value) =>
    table[value] ?? value.replaceAll('_', ' ');

/// توضیح آمادهٔ برنامه — قطعی، بدون عدد، بدون ادعای پزشکی.
///
/// این متن پشتوانهٔ همیشگی است: اگر مدل نبود، بارگذاری نشد یا خروجی‌اش از
/// گاردریل رد نشد، همین متن نشان داده می‌شود.
String templateNarration(WorkoutProgram program) {
  final focus = _fa(_focusFa, program.focus);
  final level = _fa(_levelFa, program.level);
  final place = _fa(_locationFa, program.location);
  final buffer = StringBuffer()
    ..write('برنامهٔ «${program.name}» با تمرکز بر $focus برای سطح $level')
    ..write(' در $place چیده شده است.');
  final names = program.sessions.map((s) => s.name).where((n) => n.isNotEmpty);
  if (names.isNotEmpty) {
    buffer.write(' جلسه‌ها: ${names.join('، ')}.');
  }
  buffer.write(
    ' هر جلسه را با گرم‌کردن کوتاه شروع کن، بین ست‌ها استراحت کافی بده'
    ' و اگر درد تیز حس کردی همان حرکت را متوقف کن.',
  );
  return buffer.toString();
}

/// دستور مدل — کوتاه، بدون عدد، با فهرست کارهای ممنوع.
String buildCoachPrompt(WorkoutProgram program) {
  final digest = <String>[
    'برنامه: ${program.name}',
    'هدف: ${_fa(_focusFa, program.focus)}',
    'سطح: ${_fa(_levelFa, program.level)}',
    'محل: ${_fa(_locationFa, program.location)}',
    if (program.sessions.isNotEmpty)
      'جلسه‌ها: ${program.sessions.map((s) => s.name).join(' | ')}',
  ].join('\n');
  return '''
تو دستیار یک اپ تمرینی فارسی‌زبان هستی.
در دو جملهٔ کوتاه فارسی لحن این برنامه را برای کاربر توضیح بده.
ممنوع است: عدد و درصد، مدت زمان دقیق، نام حرکت جدید، توصیهٔ پزشکی یا دارو،
ادعای تشخیص یا درمان یا اصلاح ناهنجاری، لینک.
اطلاعات برنامه:
$digest
فقط متن نهایی فارسی را بنویس.''';
}

final RegExp _digit = RegExp(r'[0-9\u06F0-\u06F9\u0660-\u0669]');
final RegExp _link = RegExp(r'https?://|www\.', caseSensitive: false);
final RegExp _persian = RegExp(r'[\u0600-\u06FF]');
const List<String> _bannedFa = <String>[
  'تشخیص',
  'درمان',
  'بیماری',
  'شفا',
  'تضمین',
  'قطعیت',
  'معجزه',
  'دارو',
  'نسخه',
  'میلی‌گرم',
  'قرص',
];

/// بازبینی خروجی مدل. `null` یعنی خروجی قابل نمایش است.
///
/// چرا اینجا و نه در Kotlin: این قواعد باید مستقل از پلتفرم و قابل بازبینی
/// باشند؛ پل بومی فقط متن را جابه‌جا می‌کند.
String? guardCoachText(String text) {
  final value = text.trim();
  if (value.isEmpty) return 'مدل متنی برنگرداند.';
  if (value.length > 1200) return 'پاسخ مدل بیش از حد بلند بود.';
  if (_digit.hasMatch(value)) return 'پاسخ مدل عدد داشت و کنار گذاشته شد.';
  if (_link.hasMatch(value)) return 'پاسخ مدل لینک داشت و کنار گذاشته شد.';
  final persianLetters = RegExp(r'[\u0600-\u06FF]').allMatches(value).length;
  if (persianLetters < 12) return 'پاسخ مدل فارسی نبود.';
  for (final word in _bannedFa) {
    if (value.contains(word)) return 'پاسخ مدل ادعای پزشکی داشت و کنار گذاشته شد.';
  }
  return null;
}

/// پاک‌سازی سبک خروجی مدل: فاصله‌های اضافی و بریدن در مرز جمله.
String cleanCoachText(String text) {
  var value = text.replaceAll(RegExp(r'[ \t]+'), ' ').trim();
  value = value.replaceAll(RegExp(r'\n{2,}'), '\n').trim();
  const limit = 600;
  if (value.length > limit) {
    final cut = value.lastIndexOf('.', limit);
    value = cut > 120 ? value.substring(0, cut + 1) : value.substring(0, limit);
  }
  if (value.isNotEmpty && !'.!؟'.contains(value[value.length - 1])) {
    value = '$value.';
  }
  return value;
}

/// اجرای مدل زبانی روی خود گوشی.
///
/// - مدل از پوشهٔ مدل‌های اپ بارگذاری می‌شود (همان فایلی که کاربر دانلود کرد)؛
/// - بارگذاری یک‌بار انجام می‌شود و بین درخواست‌ها می‌ماند؛
/// - هر خطای بومی به متن آماده برمی‌گردد و دلیلش صادقانه نمایش داده می‌شود.
class LocalLlmService {
  LocalLlmService({required this.models});

  final ModelManager models;

  static const MethodChannel _channel = MethodChannel('ir.badane/llm');

  /// اولین مدل آمادهٔ قابل اجرا. فقط `.task` — هر قالب دیگری روی گوشی اجرا نمی‌شود
  /// و اگر همان فایل انتخاب شود، خطای بومی فقط وقت کاربر را می‌گیرد.
  Future<ModelInfo?> readyModel({String? token}) async => (await pickModel(token: token)).model;

  /// انتخاب مدل + دلیل فارسی وقتی مدلی قابل اجرا نیست.
  ///
  /// «مدلی نیست» و «مدل هست ولی قالبش اجرا نمی‌شود» دو پیام متفاوت‌اند؛ یکی
  /// کاربر را به دانلود می‌فرستد و دیگری به دانلود دوباره با فایل درست.
  Future<({ModelInfo? model, String reason})> pickModel({String? token}) async {
    try {
      final all = await models.list(token: token);
      final llm = all.where((m) => m.kind == 'llm' && m.available).toList();
      final tasks = llm
          .where((m) => m.fileName.toLowerCase().endsWith('.task'))
          .toList();
      for (final model in tasks) {
        if (await models.status(model) == ModelStatus.ready) {
          return (model: model, reason: '');
        }
      }
      for (final model in llm) {
        if (await models.status(model) == ModelStatus.ready) {
          return (
            model: null,
            reason: 'فایل مدل پسوند .task ندارد و روی گوشی اجرا نمی‌شود؛ '
                'از بخش مدل دوباره دانلودش کن.',
          );
        }
      }
      return (
        model: null,
        reason: 'هنوز مدلی روی گوشی دانلود و آماده نشده است.',
      );
    } on ModelException catch (error) {
      return (model: null, reason: error.messageFa);
    } on Object {
      return (model: null, reason: 'فهرست مدل‌ها خوانده نشد.');
    }
  }

  /// وضعیت بومی (RAM کل، SDK). برای پیش‌بررسی و پیام‌های صادقانه.
  Future<Map<String, Object?>> nativeStatus() async {
    try {
      final raw = await _channel.invokeMapMethod<String, Object?>('status');
      return raw ?? const <String, Object?>{};
    } on MissingPluginException {
      throw const LocalLlmException(
        'اجرای مدل روی دستگاه فقط در نسخهٔ اندروید اپ فعال است.',
      );
    } on PlatformException catch (error) {
      throw LocalLlmException(error.message ?? 'وضعیت مدل خوانده نشد.');
    }
  }

  Future<bool> ensureLoaded(ModelInfo model) async {
    final file = await models.fileFor(model);
    if (!await file.exists() || await file.length() == 0) {
      throw const LocalLlmException('مدل روی گوشی نیست؛ اول از بخش مدل دانلودش کن.');
    }
    final status = await nativeStatus();
    final ram = (status['totalRamMb'] as num?)?.toInt() ?? 0;
    if (model.minRamMb > 0 && ram > 0 && ram < model.minRamMb) {
      throw LocalLlmException(
        'حافظهٔ این گوشی برای این مدل کافی نیست '
        '(نیاز: ${model.minRamMb} مگابایت، موجود: $ram مگابایت).',
      );
    }
    try {
      await _channel.invokeMethod<bool>('load', <String, Object?>{'path': file.path});
      return true;
    } on MissingPluginException {
      throw const LocalLlmException(
        'اجرای مدل روی دستگاه فقط در نسخهٔ اندروید اپ فعال است.',
      );
    } on PlatformException catch (error) {
      throw LocalLlmException(_loadMessage(error));
    }
  }

  String _loadMessage(PlatformException error) {
    final detail = error.message ?? '';
    if (detail.contains('model_missing')) {
      return 'فایل مدل ناقص یا صفر بایت است؛ دوباره دانلود کن.';
    }
    if (error.code == 'busy') return 'یک درخواست مدل در حال اجراست؛ کمی بعد تلاش کن.';
    return 'بارگذاری مدل روی گوشی ناموفق بود${detail.isEmpty ? '' : ' ($detail)'}.';
  }

  /// تولید متن خام از مدل. طول خروجی در سطح مدل محدود است (۱۰۲۴ توکن).
  Future<String> generate(String prompt) async {
    try {
      final text = await _channel.invokeMethod<String>(
        'generate',
        <String, Object?>{'prompt': prompt},
      );
      return text ?? '';
    } on MissingPluginException {
      throw const LocalLlmException(
        'اجرای مدل روی دستگاه فقط در نسخهٔ اندروید اپ فعال است.',
      );
    } on PlatformException catch (error) {
      throw LocalLlmException(error.message ?? 'تولید متن ناموفق بود.');
    }
  }

  /// توضیح مربی برای یک برنامه — همیشه متنی برمی‌گرداند.
  Future<CoachNarration> narrate(
    WorkoutProgram program, {
    ModelInfo? model,
    String? token,
  }) async {
    final fallback = templateNarration(program);
    var chosen = model;
    var missingReason = '';
    if (chosen == null) {
      final picked = await pickModel(token: token);
      chosen = picked.model;
      missingReason = picked.reason;
    }
    if (chosen == null) {
      return CoachNarration(
        text: fallback,
        source: NarrationSource.template,
        reasonFa: missingReason.isEmpty
            ? 'هنوز مدلی روی گوشی دانلود و آماده نشده است.'
            : missingReason,
      );
    }
    try {
      await ensureLoaded(chosen);
      final raw = await generate(buildCoachPrompt(program))
          .timeout(const Duration(seconds: 120));
      final rejection = guardCoachText(raw);
      if (rejection != null) {
        return CoachNarration(
          text: fallback,
          source: NarrationSource.template,
          reasonFa: rejection,
        );
      }
      return CoachNarration(text: cleanCoachText(raw), source: NarrationSource.device);
    } on TimeoutException {
      return CoachNarration(
        text: fallback,
        source: NarrationSource.template,
        reasonFa: 'پاسخ مدل دیر رسید؛ متن آماده نمایش داده شد.',
      );
    } on ModelException catch (error) {
      return CoachNarration(
        text: fallback,
        source: NarrationSource.template,
        reasonFa: error.messageFa,
      );
    } on LocalLlmException catch (error) {
      return CoachNarration(
        text: fallback,
        source: NarrationSource.template,
        reasonFa: error.messageFa,
      );
    } on Object catch (error) {
      return CoachNarration(
        text: fallback,
        source: NarrationSource.template,
        reasonFa: 'اجرای مدل ناموفق بود (${error.runtimeType}).',
      );
    }
  }

  Future<void> unload() async {
    try {
      await _channel.invokeMethod<void>('unload');
    } on Object {
      // خالی — آزادسازی منابع نباید جایی را بشکند.
    }
  }
}
