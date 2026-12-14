import 'package:flutter/material.dart';

import '../../core/models/models.dart';
import '../../core/services/app_services.dart';
import '../../core/services/coach_service.dart';
import '../../core/services/local_llm.dart';
import 'model_screen.dart';
import 'posture_screen.dart';

/// مربی هوشمند — فرم کوتاه، ساخت برنامه با سرور خود بدنه، نمایش نتیجه.
///
/// قواعد محصول:
/// - هیچ جملهٔ تشخیصی/درمانی در این صفحه نیست؛
/// - برنامهٔ withheld فقط دلیل و راهنمای اقدام نشان می‌دهد؛
/// - «فعال کن» برنامه را در حافظهٔ محلی نگه می‌دارد تا اجرای تمرین آفلاین بماند.
class AiScreen extends StatefulWidget {
  const AiScreen({super.key});

  @override
  State<AiScreen> createState() => _AiScreenState();
}

class _AiScreenState extends State<AiScreen> {
  // سلامت اول، عملکرد آخر — همان ترتیب موتور مربی.
  static const _goals = <(String, String)>[
    ('health', 'سلامت عمومی و پیشگیری از آسیب'),
    ('corrective', 'اصلاح ناهنجاری وضعیتی'),
    ('general_fitness', 'تناسب اندام عمومی'),
    ('fat_loss', 'کاهش چربی با حفظ عضله'),
    ('hypertrophy', 'افزایش حجم عضلانی'),
    ('strength', 'افزایش قدرت'),
  ];
  static const _levels = <(String, String)>[
    ('beginner', 'مبتدی'),
    ('intermediate', 'متوسط'),
    ('advanced', 'پیشرفته'),
  ];
  static const _equipment = <(String, String)>[
    ('bodyweight', 'وزن بدن و کش'),
    ('dumbbells', 'دمبل'),
    ('barbell', 'هالتر'),
    ('machines', 'دستگاه و کابل'),
    ('full_gym', 'باشگاه کامل'),
  ];
  static const _ages = <(String, String)>[
    ('adult_18_39', '۱۸ تا ۳۹ سال'),
    ('adult_40_59', '۴۰ تا ۵۹ سال'),
    ('adult_60_plus', '۶۰ سال و بیشتر'),
    ('under_18', 'کمتر از ۱۸ سال'),
  ];
  static const _flags = <(String, String)>[
    ('chest_pain', 'درد قفسهٔ سینه یا تنگی نفس در فعالیت'),
    ('fainting_or_dizziness', 'سرگیجه یا غش در فعالیت'),
    ('acute_injury_or_sharp_pain', 'آسیب حاد یا درد تیز و ناگهانی'),
    ('eating_disorder_history', 'سابقهٔ اختلال خوردن'),
    ('known_cardio_metabolic_disease', 'بیماری قلبی، فشار خون یا دیابت با عارضه'),
    ('recent_surgery_or_fracture', 'جراحی یا شکستگی در شش ماه گذشته'),
    ('pregnancy_or_postpartum', 'بارداری یا دورهٔ پس از زایمان'),
  ];

  String _goal = 'hypertrophy';
  String _level = 'beginner';
  String _equipmentValue = 'dumbbells';
  String _ageBand = 'adult_18_39';
  int _days = 3;
  int _minutes = 60;
  final Set<String> _selectedFlags = <String>{};
  bool _consent = false;
  bool _busy = false;
  bool _hasPosture = false;
  CoachResult? _result;
  CoachNarration? _narration;
  bool _narrating = false;

  @override
  void initState() {
    super.initState();
    _refreshPosture();
  }

  Future<void> _refreshPosture() async {
    final saved = await BadaneScope.of(context).coach.loadPosture();
    if (mounted) setState(() => _hasPosture = saved != null);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('مربی هوشمند')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_result == null) ..._form(context) else ..._outcome(context, _result!),
          const SizedBox(height: 12),
          const Text(
            'این ابزار پزشکی نیست؛ برنامه یک چارچوب تمرینی عمومی است و '
            'جای مربی، پزشک یا فیزیوتراپیست را نمی‌گیرد.',
            style: TextStyle(fontSize: 12),
            textAlign: TextAlign.center,
          ),
        ],
      ),
    );
  }

  List<Widget> _form(BuildContext context) {
    return [
      Row(
        children: [
          Expanded(
            child: OutlinedButton.icon(
              onPressed: _openPosture,
              icon: const Icon(Icons.accessibility_new, size: 18),
              label: const Text('ارزیابی پاسچر'),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: OutlinedButton.icon(
              onPressed: _openModels,
              icon: const Icon(Icons.download_outlined, size: 18),
              label: const Text('مدل‌ها'),
            ),
          ),
        ],
      ),
      if (_hasPosture)
        const Padding(
          padding: EdgeInsets.only(top: 6),
          child: Text(
            'گزارش پاسچر اخیر (اگر مربی از آن پشتیبانی کند) به برنامه اضافه می‌شود.',
            style: TextStyle(fontSize: 11),
          ),
        ),
      const SizedBox(height: 12),
      const Text('چند سؤال کوتاه تا برنامهٔ تمرینی‌ات آماده شود.'),
      const SizedBox(height: 12),
      DropdownButtonFormField<String>(
        initialValue: _goal,
        decoration: const InputDecoration(labelText: 'هدف'),
        items: [
          for (final item in _goals)
            DropdownMenuItem(value: item.$1, child: Text(item.$2)),
        ],
        onChanged: (value) => setState(() => _goal = value ?? _goal),
      ),
      const SizedBox(height: 8),
      DropdownButtonFormField<String>(
        initialValue: _level,
        decoration: const InputDecoration(labelText: 'سطح تجربه'),
        items: [
          for (final item in _levels)
            DropdownMenuItem(value: item.$1, child: Text(item.$2)),
        ],
        onChanged: (value) => setState(() => _level = value ?? _level),
      ),
      const SizedBox(height: 8),
      DropdownButtonFormField<String>(
        initialValue: _equipmentValue,
        decoration: const InputDecoration(labelText: 'تجهیزات'),
        items: [
          for (final item in _equipment)
            DropdownMenuItem(value: item.$1, child: Text(item.$2)),
        ],
        onChanged: (value) => setState(() => _equipmentValue = value ?? _equipmentValue),
      ),
      const SizedBox(height: 8),
      DropdownButtonFormField<String>(
        initialValue: _ageBand,
        decoration: const InputDecoration(labelText: 'بازهٔ سنی'),
        items: [
          for (final item in _ages)
            DropdownMenuItem(value: item.$1, child: Text(item.$2)),
        ],
        onChanged: (value) => setState(() => _ageBand = value ?? _ageBand),
      ),
      const SizedBox(height: 12),
      Text('روز در هفته: $_days'),
      Slider(
        value: _days.toDouble(),
        min: 2,
        max: 6,
        divisions: 4,
        label: '$_days',
        onChanged: (value) => setState(() => _days = value.round()),
      ),
      DropdownButtonFormField<int>(
        initialValue: _minutes,
        decoration: const InputDecoration(labelText: 'مدت هر جلسه'),
        items: const [
          DropdownMenuItem(value: 30, child: Text('۳۰ دقیقه')),
          DropdownMenuItem(value: 45, child: Text('۴۵ دقیقه')),
          DropdownMenuItem(value: 60, child: Text('۶۰ دقیقه')),
          DropdownMenuItem(value: 75, child: Text('۷۵ دقیقه')),
          DropdownMenuItem(value: 90, child: Text('۹۰ دقیقه')),
        ],
        onChanged: (value) => setState(() => _minutes = value ?? _minutes),
      ),
      const SizedBox(height: 16),
      const Text('چک‌لیست ایمنی', style: TextStyle(fontWeight: FontWeight.bold)),
      const Text(
        'اگر هرکدام را داری، علامت بزن؛ برنامه ممکن است صادر نشود.',
        style: TextStyle(fontSize: 12),
      ),
      for (final flag in _flags)
        CheckboxListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          value: _selectedFlags.contains(flag.$1),
          title: Text(flag.$2, style: const TextStyle(fontSize: 13)),
          onChanged: (checked) => setState(() {
            checked == true ? _selectedFlags.add(flag.$1) : _selectedFlags.remove(flag.$1);
          }),
        ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        value: _consent,
        title: const Text(
          'می‌دانم این برنامه ابزار پزشکی نیست و پیش از شروع تمرین سنگین، '
          'با پزشک یا مربی مشورت می‌کنم.',
          style: TextStyle(fontSize: 12),
        ),
        onChanged: (checked) => setState(() => _consent = checked == true),
      ),
      const SizedBox(height: 8),
      FilledButton(
        onPressed: _busy || !_consent ? null : _submit,
        child: _busy
            ? const SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Text('ساخت برنامه'),
      ),
    ];
  }

  List<Widget> _outcome(BuildContext context, CoachResult result) {
    if (result.isWithheld) {
      return [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('برنامه صادر نشد',
                    style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 8),
                for (final reason in result.withheldReasonsFa)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text('• $reason', style: const TextStyle(fontSize: 13)),
                  ),
                const SizedBox(height: 8),
                for (final action in result.withheldActionsFa)
                  Text(action, style: const TextStyle(fontSize: 12)),
                const SizedBox(height: 8),
                Text(result.noticeFa, style: const TextStyle(fontSize: 11)),
              ],
            ),
          ),
        ),
        OutlinedButton(
          onPressed: () => setState(() => _result = null),
          child: const Text('تغییر پاسخ‌ها'),
        ),
      ];
    }

    final program = result.program!;
    return [
      Text(program.name, style: Theme.of(context).textTheme.titleLarge),
      Text('${program.daysPerWeek} روز در هفته • ${program.location}'),
      const SizedBox(height: 12),
      for (final session in program.sessions)
        Card(
          child: ExpansionTile(
            title: Text(session.name),
            subtitle: Text('${session.exercises.length} حرکت'),
            children: [
              for (final item in session.exercises)
                ListTile(
                  dense: true,
                  title: Text(_exerciseName(context, item)),
                  subtitle: Text(
                    '${item.sets} ست × '
                    '${item.repsLabel.isEmpty ? '${item.reps}' : item.repsLabel}'
                    '${item.unitFa.isEmpty ? '' : ' ${item.unitFa}'}'
                    ' • استراحت ${item.restSec} ثانیه',
                  ),
                ),
            ],
          ),
        ),
      if (result.correctiveFa.isNotEmpty) ...[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('حرکات اصلاحی بر اساس سیگنال پاسچر',
                    style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 6),
                for (final line in result.correctiveFa)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text('• $line', style: const TextStyle(fontSize: 12)),
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
      ],
      _narrationCard(context, program),
      if (result.summaryFa.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text(result.summaryFa, style: const TextStyle(fontSize: 13)),
      ],
      const SizedBox(height: 12),
      FilledButton(
        onPressed: () => _activate(context, program),
        child: const Text('این برنامه را فعال کن'),
      ),
      TextButton(
        onPressed: () => setState(() => _result = null),
        child: const Text('ساخت دوباره'),
      ),
    ];
  }

  /// توضیح مربی — روی گوشی اجرا می‌شود و اگر نشد، متن آماده را با دلیل نشان می‌دهد.
  Widget _narrationCard(BuildContext context, WorkoutProgram program) {
    final narration = _narration;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.memory, size: 18),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'توضیح مربی از مدل روی گوشی',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                ),
              ],
            ),
            if (narration != null) ...[
              const SizedBox(height: 8),
              Text(narration.text, style: const TextStyle(fontSize: 13, height: 1.7)),
              const SizedBox(height: 6),
              Text(
                narration.fromDevice
                    ? 'نوشتهٔ مدل روی همین گوشی — بدون ارسال برنامه به سرور'
                    : 'متن آمادهٔ برنامه (مدل استفاده نشد)',
                style: TextStyle(
                  fontSize: 11,
                  color: narration.fromDevice
                      ? Colors.green.shade700
                      : Theme.of(context).colorScheme.outline,
                ),
              ),
              if (!narration.fromDevice && narration.reasonFa.isNotEmpty) ...[
                const SizedBox(height: 2),
                Text(narration.reasonFa, style: const TextStyle(fontSize: 11)),
              ],
            ],
            const SizedBox(height: 8),
            Row(
              children: [
                FilledButton.tonal(
                  onPressed: _narrating ? null : () => _narrate(program),
                  child: _narrating
                      ? const SizedBox(
                          height: 18,
                          width: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Text(narration == null ? 'بنویس' : 'دوباره بنویس'),
                ),
                const SizedBox(width: 8),
                TextButton(
                  onPressed: _openModels,
                  child: const Text('مدل روی گوشی'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _narrate(WorkoutProgram program) async {
    final services = BadaneScope.of(context);
    setState(() => _narrating = true);
    try {
      final account = await services.account.loadAccount();
      final narration = await services.llm.narrate(
        program,
        token: account?.accessToken,
      );
      if (!mounted) return;
      setState(() => _narration = narration);
    } finally {
      if (mounted) setState(() => _narrating = false);
    }
  }

  String _exerciseName(BuildContext context, SessionExercise item) {
    if (item.nameFa.isNotEmpty) return item.nameFa;
    final found = BadaneScope.of(context).content.exerciseById(item.exerciseId);
    return found?.nameFa ?? item.exerciseId;
  }

  Future<void> _openPosture() async {
    await Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => const PostureScreen()),
    );
    await _refreshPosture();
  }

  Future<void> _openModels() async {
    await Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => const ModelScreen()),
    );
  }

  Future<void> _submit() async {
    final services = BadaneScope.of(context);
    setState(() => _busy = true);
    try {
      final account = await services.account.loadAccount();
      if (account == null || account.accessToken.isEmpty) {
        _show('برای ساخت برنامه باید وارد حساب شوی.');
        return;
      }
      final result = await services.coach.generate(
        accessToken: account.accessToken,
        profile: <String, Object?>{
          'goal': _goal,
          'experience': _level,
          'days_per_week': _days,
          'session_minutes': _minutes,
          'equipment': _equipmentValue,
          'age_band': _ageBand,
          'red_flags': _selectedFlags.toList(),
          'medical_clearance': false,
          'include_posture_emphasis': true,
        },
      );
      if (!mounted) return;
      setState(() {
        _result = result;
        _narration = null;
      });
    } on CoachException catch (error) {
      if (!mounted) return;
      _show(error.messageFa);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _activate(BuildContext context, WorkoutProgram program) async {
    final services = BadaneScope.of(context);
    services.content.attachUserPrograms([program]);
    await services.progress.setActiveProgram(program.id);
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('برنامهٔ «${program.name}» فعال شد')),
    );
    Navigator.of(context).pop();
  }

  void _show(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }
}
