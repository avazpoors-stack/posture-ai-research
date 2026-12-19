import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:badane/core/models/models.dart';
import 'package:badane/core/services/local_llm.dart';

/// تست‌های محلی برای «توضیح مربی» — همان مخزنی را می‌خوانند که
/// `tools/local_llm_harness.py` در پایتون اجرا می‌کند، تا دو پیاده‌سازی از هم دور نشوند.
///
/// اجرا: `flutter test test/local_llm_test.dart` (از پوشهٔ app).
/// این فایل در محیط ساختِ این ریپو اجرا نشده است؛ Dart SDK موجود نبود.
void main() {
  late Map<String, dynamic> cases;
  late WorkoutProgram program;

  setUpAll(() {
    final raw = File('test/fixtures/local_llm_cases.json').readAsStringSync();
    cases = jsonDecode(raw) as Map<String, dynamic>;
    final data = cases['program'] as Map<String, dynamic>;
    program = WorkoutProgram(
      id: 'test',
      name: data['name'] as String,
      level: data['level'] as String,
      location: data['location'] as String,
      daysPerWeek: (data['sessions'] as List<dynamic>).length,
      focus: data['focus'] as String,
      sessions: (data['sessions'] as List<dynamic>)
          .map((item) => ProgramSession(
                id: 's',
                name: (item as Map<String, dynamic>)['name'] as String,
                exercises: const <SessionExercise>[],
              ))
          .toList(),
    );
  });

  test('guard: هر نمونه همان انتظار را دارد', () {
    for (final item in cases['guard'] as List<dynamic>) {
      final data = item as Map<String, dynamic>;
      final id = data['id'] as String;
      final text = data['text'] as String;
      final expectOk = data['expect'] == 'ok';
      final reason = guardCoachText(text);
      expect(reason == null, expectOk, reason: '$id → ${reason ?? "پذیرفته شد"}');
      if (expectOk) continue;
      final contains = data['reason_contains'] as String?;
      if (contains != null) {
        expect(reason, contains, reason: '$id باید دلیل «$contains» بدهد');
      }
    }
  });

  test('clean: فاصله، خط جدید و نقطهٔ پایانی', () {
    for (final item in cases['clean'] as List<dynamic>) {
      final data = item as Map<String, dynamic>;
      expect(
        cleanCoachText(data['text'] as String),
        data['expect'],
        reason: data['id'] as String,
      );
    }
  });

  test('قالب: بدون عدد، بازتولیدپذیر و شامل نام جلسه‌ها', () {
    final text = templateNarration(program);
    expect(RegExp(r'[0-9\u06F0-\u06F9\u0660-\u0669]').hasMatch(text), isFalse);
    expect(templateNarration(program), text);
    for (final session in program.sessions) {
      expect(text, contains(session.name));
    }
    expect(guardCoachText(text), isNull, reason: 'خودِ متن آماده باید از بازبینی بگذرد');
  });

  test('پرامپت: بدون عدد و با ممنوعیت‌های صریح', () {
    final prompt = buildCoachPrompt(program);
    expect(RegExp(r'[0-9\u06F0-\u06F9\u0660-\u0669]').hasMatch(prompt), isFalse);
    expect(prompt, contains('عدد'));
    expect(prompt, contains('لینک'));
    expect(prompt, contains('تشخیص'));
  });

  test('guard: متن انگلیسی و خالی رد می‌شوند', () {
    expect(guardCoachText('This is an English-only answer about training.'), isNotNull);
    expect(guardCoachText('   '), isNotNull);
  });

  test('guard: خروجی با عدد فارسی و لینک رد می‌شود', () {
    expect(guardCoachText('این برنامه ۳ هفته‌ای است و خوب پیش می‌رود.'), isNotNull);
    expect(guardCoachText('برای جزئیات به https://example.com برو و بخوان.'), isNotNull);
  });
}
