"""The Coach v1 exercise library.

It is plain data: no model, no ranking learned from people, no hidden weights.
Each exercise declares the movement pattern it fills, the equipment tier it
needs, a difficulty level and one or two technique cues.

Licence/attribution note: names and cues are original text written for this
project; no third-party program or dataset is copied here.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PATTERNS = (
    "squat",
    "hinge",
    "lunge",
    "horizontal_push",
    "vertical_push",
    "horizontal_pull",
    "vertical_pull",
    "lateral_raise",
    "rear_delt",
    "biceps",
    "triceps",
    "calf",
    "core",
    "leg_curl",
    "leg_extension",
)

EQUIPMENT_TAGS = ("bodyweight", "dumbbells", "barbell", "machines")

EXERCISE_KINDS = ("compound", "isolation", "core")


@dataclass(frozen=True)
class Exercise:
    id: str
    name_fa: str
    pattern: str
    muscle: str
    equipment: str
    difficulty: int = 1
    kind: str = "compound"
    secondary: tuple[str, ...] = ()
    supported: bool = False
    measure: str = "reps"  # reps | time | distance
    cues: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.pattern not in PATTERNS:
            raise ValueError(f"unknown pattern {self.pattern!r} for {self.id}")
        if self.equipment not in EQUIPMENT_TAGS:
            raise ValueError(f"unknown equipment {self.equipment!r} for {self.id}")
        if self.kind not in EXERCISE_KINDS:
            raise ValueError(f"unknown kind {self.kind!r} for {self.id}")
        if not 1 <= self.difficulty <= 3:
            raise ValueError(f"difficulty out of range for {self.id}")
        if self.measure not in ("reps", "time", "distance"):
            raise ValueError(f"unknown measure {self.measure!r} for {self.id}")


def _e(*args, **kwargs) -> Exercise:
    return Exercise(*args, **kwargs)


EXERCISES: tuple[Exercise, ...] = (
    # ------------------------------------------------------------------ squat
    _e("bw_squat", "اسکوات با وزن بدن", "squat", "quads", "bodyweight", 1, "compound",
       ("glutes", "core"), cues=("وزن روی تمام کف پا و زانو هم‌جهت پنجه.",)),
    _e("bw_wall_sit", "نشستن روی دیوار", "leg_extension", "quads", "bodyweight", 1, "isolation",
       (), measure="time", supported=True, cues=("کمر به دیوار چسبیده و زانو حدود ۹۰ درجه.",)),
    _e("bw_bulgarian_squat", "اسکوات بلغاری با وزن بدن", "squat", "quads", "bodyweight", 2, "compound",
       ("glutes",), cues=("پای عقب روی نیمکت، تنه کمی جلو و کنترل تعادل.",)),
    _e("db_goblet_squat", "اسکوات گابلت", "squat", "quads", "dumbbells", 1, "compound",
       ("glutes", "core"), cues=("دمبل در قفسهٔ سینه، آرنج بین زانوها در پایین.",)),
    _e("db_split_squat", "اسکوات اسپلیت با دمبل", "squat", "quads", "dumbbells", 2, "compound",
       ("glutes",), cues=("فاصلهٔ پا ثابت و تنه عمود.",)),
    _e("bb_back_squat", "اسکوات پشت هالتر", "squat", "quads", "barbell", 2, "compound",
       ("glutes", "core"), cues=("هالتر روی عضلات پشت شانه، شکم سفت و مسیر کنترل‌شده.",)),
    _e("bb_front_squat", "اسکوات جلو هالتر", "squat", "quads", "barbell", 3, "compound",
       ("core",), cues=("آرنج بالا، تنه عمود و کف پا ثابت.",)),
    _e("machine_leg_press", "پرس پا دستگاه", "squat", "quads", "machines", 1, "compound",
       ("glutes",), supported=True, cues=("کمر به تکیه‌گاه چسبیده و زانو در پایین قفل نشود.",)),
    _e("machine_hack_squat", "هاک اسکوات", "squat", "quads", "machines", 2, "compound",
       ("glutes",), supported=True, cues=("دامنهٔ کنترل‌شده و فشار روی تمام کف پا.",)),
    _e("machine_smith_squat", "اسکوات اسمیت", "squat", "quads", "machines", 2, "compound",
       ("glutes",), supported=True, cues=("پا کمی جلوتر و کمر در وضعیت طبیعی.",)),

    # ------------------------------------------------------------------ hinge
    _e("bw_glute_bridge", "پل باسن", "hinge", "glutes", "bodyweight", 1, "compound",
       ("hamstrings", "core"), supported=True, cues=("در بالا باسن را جمع کن و کمر را بیش از حد قوس نده.",)),
    _e("bw_single_leg_bridge", "پل باسن تک‌پا", "hinge", "glutes", "bodyweight", 2, "compound",
       ("hamstrings", "core"), supported=True, cues=("لگن در بالا هم‌سطح بماند.",)),
    _e("bw_good_morning", "صبح‌بخیر با وزن بدن", "hinge", "hamstrings", "bodyweight", 2, "compound",
       ("glutes",), cues=("لگن را عقب ببر و کمر را صاف نگه دار.",)),
    _e("db_rdl", "ددلیفت رومانیایی دمبل", "hinge", "hamstrings", "dumbbells", 1, "compound",
       ("glutes", "core"), cues=("دمبل نزدیک بدن و لگن به سمت عقب.",)),
    _e("db_hip_thrust", "هیپ تراست دمبل", "hinge", "glutes", "dumbbells", 1, "compound",
       ("hamstrings",), supported=True, cues=("شانه روی نیمکت و انقباض باسن در بالا.",)),
    _e("db_swing", "سوئینگ دمبل", "hinge", "glutes", "dumbbells", 2, "compound",
       ("hamstrings", "core"), cues=("حرکت از لگن، نه از کمر؛ دمبل تا سطح سینه.",)),
    _e("bb_deadlift", "ددلیفت هالتر", "hinge", "hamstrings", "barbell", 3, "compound",
       ("glutes", "back", "core"), cues=("هالتر نزدیک ساق، کمر صاف و فشار از پا.",)),
    _e("bb_rdl", "ددلیفت رومانیایی هالتر", "hinge", "hamstrings", "barbell", 2, "compound",
       ("glutes", "core"), cues=("زانو کمی خم و هالتر در مسیر نزدیک به پا.",)),
    _e("bb_hip_thrust", "هیپ تراست هالتر", "hinge", "glutes", "barbell", 2, "compound",
       ("hamstrings",), supported=True, cues=("پشت روی نیمکت، دنده‌ها پایین و باسن در بالا منقبض.",)),
    _e("bb_good_morning", "صبح‌بخیر هالتر", "hinge", "hamstrings", "barbell", 2, "compound",
       ("glutes", "core"), cues=("بار سبک، لگن عقب و ستون فقرات پایدار.",)),
    _e("machine_pull_through", "پول‌ترو کابل", "hinge", "glutes", "machines", 1, "compound",
       ("hamstrings",), cues=("کابل بین پاها و حرکت از لگن.",)),
    _e("machine_back_extension", "فیلهٔ کمر دستگاه", "hinge", "hamstrings", "machines", 1, "compound",
       ("glutes", "core"), supported=True, cues=("حرکت آرام و بدون هایپراکستنشن.",)),

    # ------------------------------------------------------------------ lunge
    _e("bw_reverse_lunge", "لانژ عقب", "lunge", "quads", "bodyweight", 1, "compound",
       ("glutes",), cues=("زانوی جلو ثابت و تنه عمود.",)),
    _e("bw_step_up", "بالا رفتن از پله", "lunge", "quads", "bodyweight", 1, "compound",
       ("glutes",), cues=("فشار روی پای بالا و کنترل در پایین آمدن.",)),
    _e("bw_walking_lunge", "لانژ راه‌رونده", "lunge", "quads", "bodyweight", 2, "compound",
       ("glutes", "core"), cues=("قدم‌های کوتاه و تعادل پایدار.",)),
    _e("db_reverse_lunge", "لانژ عقب با دمبل", "lunge", "quads", "dumbbells", 1, "compound",
       ("glutes",), cues=("دمبل‌ها کنار بدن و تنه عمود.",)),
    _e("db_step_up", "بالا رفتن از پله با دمبل", "lunge", "quads", "dumbbells", 1, "compound",
       ("glutes",), cues=("زانوی پای بالا در پایین آمدن کنترل شود.",)),
    _e("db_bulgarian_split", "اسکوات بلغاری دمبل", "lunge", "quads", "dumbbells", 2, "compound",
       ("glutes",), cues=("تنه کمی جلو و فشار روی پای جلو.",)),
    _e("bb_lunge", "لانژ با هالتر", "lunge", "quads", "barbell", 3, "compound",
       ("glutes", "core"), cues=("بار سبک تا تثبیت تعادل، تنه عمود.",)),
    _e("machine_single_leg_press", "پرس پای تک‌پا", "lunge", "quads", "machines", 2, "compound",
       ("glutes",), supported=True, cues=("لگن روی تکیه‌گاه ثابت و مسیر زانو کنترل‌شده.",)),

    # -------------------------------------------------------- horizontal push
    _e("bw_incline_pushup", "شنا سوئدی با دست بالا", "horizontal_push", "chest", "bodyweight", 1, "compound",
       ("triceps", "shoulders"), cues=("بدن یک خط مستقیم و آرنج حدود ۴۵ درجه.",)),
    _e("bw_pushup", "شنا سوئدی", "horizontal_push", "chest", "bodyweight", 2, "compound",
       ("triceps", "shoulders", "core"), cues=("شکم سفت و بدون افتادن لگن.",)),
    _e("bw_decline_pushup", "شنا سوئدی با پا بالا", "horizontal_push", "chest", "bodyweight", 3, "compound",
       ("triceps", "shoulders", "core"), cues=("فشار بیشتر روی بالاسینه و تنه ثابت.",)),
    _e("db_bench_press", "پرس سینه با دمبل", "horizontal_push", "chest", "dumbbells", 1, "compound",
       ("triceps", "shoulders"), supported=True, cues=("کتف جمع، مچ بالای آرنج و مسیر کنترل‌شده.",)),
    _e("db_incline_press", "پرس بالاسینه با دمبل", "horizontal_push", "chest", "dumbbells", 2, "compound",
       ("triceps", "shoulders"), supported=True, cues=("شیب ملایم و بدون قوس زیاد کمر.",)),
    _e("db_floor_press", "پرس سینه روی زمین", "horizontal_push", "chest", "dumbbells", 1, "compound",
       ("triceps",), supported=True, cues=("آرنج تا زمین و توقف کوتاه.",)),
    _e("bb_bench_press", "پرس سینه هالتر", "horizontal_push", "chest", "barbell", 2, "compound",
       ("triceps", "shoulders"), supported=True, cues=("کتف جمع، پا ثابت و مسیر میله کنترل‌شده.",)),
    _e("bb_incline_bench", "پرس بالاسینه هالتر", "horizontal_push", "chest", "barbell", 2, "compound",
       ("triceps", "shoulders"), supported=True, cues=("شیب ملایم و بدون پرش میله.",)),
    _e("machine_chest_press", "پرس سینه دستگاه", "horizontal_push", "chest", "machines", 1, "compound",
       ("triceps", "shoulders"), supported=True, cues=("کتف جمع و دامنهٔ کامل ولی بی‌خطر.",)),
    _e("machine_pec_deck", "پک دک", "horizontal_push", "chest", "machines", 1, "isolation",
       (), supported=True, cues=("آرنج کمی خم و مکث کوتاه در بسته.",)),
    _e("machine_cable_fly", "کراس اور کابل", "horizontal_push", "chest", "machines", 1, "isolation",
       (), cues=("حرکت نرم و بدون کشیدن شانه به جلو.",)),

    # ---------------------------------------------------------- vertical push
    _e("bw_pike_pushup", "شنا سوئدی پایک", "vertical_push", "shoulders", "bodyweight", 2, "compound",
       ("triceps",), cues=("لگن بالا و سر بین دست‌ها در پایین.",)),
    _e("bw_wall_press", "پرس دست‌دست روی دیوار", "vertical_push", "shoulders", "bodyweight", 3, "compound",
       ("triceps", "core"), cues=("شکم سفت و بدن نزدیک دیوار.",)),
    _e("db_shoulder_press", "پرس سرشانه دمبل", "vertical_push", "shoulders", "dumbbells", 1, "compound",
       ("triceps",), supported=True, cues=("دنده‌ها پایین و بدون قوس زیاد کمر.",)),
    _e("db_arnold_press", "پرس آرنولد", "vertical_push", "shoulders", "dumbbells", 2, "compound",
       ("triceps",), supported=True, cues=("چرخش نرم و دامنهٔ کنترل‌شده.",)),
    _e("bb_overhead_press", "پرس سرشانه ایستاده هالتر", "vertical_push", "shoulders", "barbell", 2, "compound",
       ("triceps", "core"), cues=("شکم سفت، دنده‌ها پایین و مسیر مستقیم.",)),
    _e("bb_push_press", "پوش پرس", "vertical_push", "shoulders", "barbell", 3, "compound",
       ("triceps", "core"), cues=("خیز کوچک از پا و فشار کنترل‌شده.",)),
    _e("machine_shoulder_press", "پرس سرشانه دستگاه", "vertical_push", "shoulders", "machines", 1, "compound",
       ("triceps",), supported=True, cues=("کمر به تکیه‌گاه و دامنهٔ بی‌خطر.",)),

    # -------------------------------------------------------- horizontal pull
    _e("bw_band_row", "پارویی با کش", "horizontal_pull", "back", "bodyweight", 1, "compound",
       ("biceps",), cues=("اول کتف عقب و بعد آرنج؛ بدون تاب تنه.",)),
    _e("bw_prone_row", "پارویی روی شکم", "horizontal_pull", "back", "bodyweight", 1, "compound",
       ("rear_delt",), supported=True, cues=("شانه پایین و کشیدن آرنج به سمت پهلو.",)),
    _e("db_one_arm_row", "پارویی تک‌دست دمبل", "horizontal_pull", "back", "dumbbells", 1, "compound",
       ("biceps",), supported=True, cues=("کمر صاف و کشیدن آرنج به سمت لگن.",)),
    _e("db_chest_supported_row", "پارویی روی نیمکت", "horizontal_pull", "back", "dumbbells", 1, "compound",
       ("biceps",), supported=True, cues=("تنه روی نیمکت ثابت و کتف جمع.",)),
    _e("bb_bent_over_row", "پارویی خم هالتر", "horizontal_pull", "back", "barbell", 2, "compound",
       ("biceps", "core"), cues=("تنه ثابت و کشیدن میله به سمت ناف.",)),
    _e("bb_pendlay_row", "پارویی پندلی", "horizontal_pull", "back", "barbell", 3, "compound",
       ("biceps", "core"), cues=("هر تکرار از زمین و بدون تاب بدن.",)),
    _e("machine_seated_row", "پارویی نشسته کابل", "horizontal_pull", "back", "machines", 1, "compound",
       ("biceps",), supported=True, cues=("تنه ثابت و کتف جمع در پایان.",)),
    _e("machine_row", "پارویی دستگاه", "horizontal_pull", "back", "machines", 1, "compound",
       ("biceps",), supported=True, cues=("بدون کشیدن شانه به جلو و با دامنهٔ کامل.",)),

    # ---------------------------------------------------------- vertical pull
    _e("bw_band_pulldown", "لت پول‌داون با کش", "vertical_pull", "back", "bodyweight", 1, "compound",
       ("biceps",), cues=("شانه پایین و کشیدن آرنج به سمت پهلو.",)),
    _e("bw_hanging_hold", "آویزان شدن از میله", "vertical_pull", "back", "barbell", 2, "compound",
       ("biceps", "core"), measure="time", cues=("مکث آرام روی میله و بدون تاب دادن.",)),
    _e("db_pullover", "پول اور دمبل", "vertical_pull", "back", "dumbbells", 1, "compound",
       ("chest",), supported=True, cues=("حرکت آرام و بدون قوس زیاد کمر.",)),
    _e("bb_landmine_pulldown", "لت پول‌داون لندماین", "vertical_pull", "back", "barbell", 2, "compound",
       ("biceps",), cues=("تنه کمی عقب و کشیدن به سمت سینه.",)),
    _e("machine_lat_pulldown", "لت پول‌داون", "vertical_pull", "back", "machines", 1, "compound",
       ("biceps",), supported=True, cues=("بدون تاب و با کشیدن کتف به پایین.",)),
    _e("machine_assisted_pullup", "بارفیکس کمکی دستگاه", "vertical_pull", "back", "machines", 1, "compound",
       ("biceps",), cues=("دامنهٔ کامل و کنترل در پایین.",)),
    _e("machine_cable_pullover", "پول اور کابل", "vertical_pull", "back", "machines", 2, "isolation",
       (), supported=True, cues=("آرنج ثابت و کشیدن میله تا نزدیک ران.",)),

    # --------------------------------------------------------- lateral raise
    _e("bw_lateral_raise", "بالا بردن بازو از طرفین بدون وزنه", "lateral_raise", "shoulders", "bodyweight", 1, "isolation",
       (), cues=("شانه پایین و حرکت آهسته.",)),
    _e("db_lateral_raise", "نشر از طرفین دمبل", "lateral_raise", "shoulders", "dumbbells", 1, "isolation",
       (), cues=("آرنج کمی خم و بدون تاب بدن.",)),
    _e("db_front_raise", "نشر از جلو دمبل", "lateral_raise", "shoulders", "dumbbells", 1, "isolation",
       (), cues=("دامنه تا سطح شانه و تنه ثابت.",)),
    _e("bb_upright_row", "نشر از طرفین هالتر", "lateral_raise", "shoulders", "barbell", 2, "isolation",
       ("rear_delt",), cues=("میله نزدیک بدن و آرنج بالاتر از مچ.",)),
    _e("machine_cable_lateral", "نشر جانب کابل", "lateral_raise", "shoulders", "machines", 1, "isolation",
       (), cues=("کشش ثابت و مسیر کنترل‌شده.",)),

    # ------------------------------------------------------------- rear delt
    _e("bw_prone_y", "کشش Y روی شکم", "rear_delt", "shoulders", "bodyweight", 1, "isolation",
       ("back",), supported=True, cues=("شانه پایین و بالا بردن آرنج به شکل Y.",)),
    _e("bw_swimmer", "شنای شناگر روی شکم", "rear_delt", "shoulders", "bodyweight", 1, "isolation",
       ("back",), supported=True, cues=("حرکت متناوب دست‌ها و پاها با تنفس آرام.",)),
    _e("db_rear_delt_fly", "نشر خم دمبل", "rear_delt", "shoulders", "dumbbells", 1, "isolation",
       ("back",), cues=("تنه خم و آرنج کمی خم؛ بدون کشیدن گردن.",)),
    _e("db_high_pull", "های پول دمبل", "rear_delt", "shoulders", "dumbbells", 2, "compound",
       ("biceps",), cues=("آرنج بالا و بار سبک.",)),
    _e("bb_high_pull", "های پول هالتر", "rear_delt", "shoulders", "barbell", 2, "compound",
       ("biceps",), cues=("میله نزدیک بدن و بدون بالا بردن شانه تا گوش.",)),
    _e("machine_face_pull", "فیس پول کابل", "rear_delt", "shoulders", "machines", 1, "isolation",
       ("back",), cues=("کشیدن طناب به سمت صورت و جمع کردن کتف.",)),
    _e("machine_reverse_pec_deck", "نشر خم دستگاه", "rear_delt", "shoulders", "machines", 1, "isolation",
       (), supported=True, cues=("آرنج کمی خم و مکث کوتاه.",)),

    # --------------------------------------------------------------- biceps
    _e("bw_towel_curl", "جلوبازو با حوله", "biceps", "biceps", "bodyweight", 1, "isolation",
       (), cues=("مقاومت با دست دیگر و آرنج ثابت.",)),
    _e("db_curl", "جلوبازو دمبل", "biceps", "biceps", "dumbbells", 1, "isolation",
       (), cues=("آرنج نزدیک تنه و پایین آمدن آهسته.",)),
    _e("db_hammer_curl", "جلوبازو چکشی", "biceps", "biceps", "dumbbells", 1, "isolation",
       (), cues=("مچ ثابت و بدون تاب بدن.",)),
    _e("bb_curl", "جلوبازو هالتر", "biceps", "biceps", "barbell", 1, "isolation",
       (), cues=("بدون تاب کمر و دامنهٔ کامل.",)),
    _e("machine_cable_curl", "جلوبازو کابل", "biceps", "biceps", "machines", 1, "isolation",
       (), cues=("کشش ثابت و آرنج ثابت.",)),
    _e("machine_preacher_curl", "جلوبازو لاری", "biceps", "biceps", "machines", 1, "isolation",
       (), supported=True, cues=("بازو روی پد و بدون کمک گرفتن از شانه.",)),

    # -------------------------------------------------------------- triceps
    _e("bw_triceps_extension", "پشت بازو با وزن بدن", "triceps", "triceps", "bodyweight", 1, "isolation",
       (), supported=True, cues=("آرنج ثابت و دامنهٔ کنترل‌شده.",)),
    _e("bw_bench_dip", "دیپ روی نیمکت", "triceps", "triceps", "bodyweight", 2, "compound",
       ("chest",), cues=("شانه پایین و بدون فرو رفتن زیاد.",)),
    _e("bw_close_pushup", "شنا سوئدی دست‌جمع", "triceps", "triceps", "bodyweight", 2, "compound",
       ("chest", "core"), cues=("آرنج نزدیک بدن و تنه ثابت.",)),
    _e("db_overhead_extension", "پشت بازو بالای سر دمبل", "triceps", "triceps", "dumbbells", 1, "isolation",
       (), supported=True, cues=("آرنج نزدیک سر و بدون قوس کمر.",)),
    _e("db_kickback", "پشت بازو کیک‌بک", "triceps", "triceps", "dumbbells", 1, "isolation",
       (), cues=("تنه ثابت و باز کردن کامل آرنج.",)),
    _e("bb_skull_crusher", "پشت بازو هالتر", "triceps", "triceps", "barbell", 2, "isolation",
       (), supported=True, cues=("آرنج ثابت و مسیر کنترل‌شده.",)),
    _e("bb_close_grip_bench", "پرس سینه دست‌جمع", "triceps", "triceps", "barbell", 2, "compound",
       ("chest",), supported=True, cues=("فاصلهٔ دست کمی باریک‌تر از شانه.",)),
    _e("machine_cable_pushdown", "پشت بازو کابل", "triceps", "triceps", "machines", 1, "isolation",
       (), cues=("آرنج چسبیده به پهلو و بدون تاب.",)),
    _e("machine_dip", "دیپ دستگاه", "triceps", "triceps", "machines", 1, "compound",
       ("chest",), supported=True, cues=("دامنهٔ بی‌خطر و شانه پایین.",)),

    # ----------------------------------------------------------------- calf
    _e("bw_calf_raise", "ساق پا ایستاده", "calf", "calves", "bodyweight", 1, "isolation",
       (), cues=("مکث کوتاه در بالا و کشش کامل در پایین.",)),
    _e("bw_single_leg_calf_raise", "ساق پا تک‌پا", "calf", "calves", "bodyweight", 1, "isolation",
       (), cues=("تعادل با دست و دامنهٔ کامل.",)),
    _e("db_calf_raise", "ساق پا با دمبل", "calf", "calves", "dumbbells", 1, "isolation",
       (), cues=("حرکت آهسته و بدون فنر زدن.",)),
    _e("bb_calf_raise", "ساق پا هالتر", "calf", "calves", "barbell", 2, "isolation",
       (), cues=("بار سبک و دامنهٔ کامل.",)),
    _e("machine_calf_raise", "ساق پا دستگاه", "calf", "calves", "machines", 1, "isolation",
       (), supported=True, cues=("مکث در بالا و پایین کنترل‌شده.",)),
    _e("machine_seated_calf", "ساق پا نشسته", "calf", "calves", "machines", 1, "isolation",
       (), supported=True, cues=("زانو حدود ۹۰ درجه و دامنهٔ کامل.",)),

    # ----------------------------------------------------------------- core
    _e("bw_plank", "پلانک", "core", "core", "bodyweight", 1, "core",
       (), supported=True, measure="time", cues=("بدن یک خط مستقیم و شکم سفت.",)),
    _e("bw_side_plank", "پلانک طرفی", "core", "core", "bodyweight", 1, "core",
       (), supported=True, measure="time", cues=("لگن بالا و بدن در یک خط.",)),
    _e("bw_dead_bug", "دد باگ", "core", "core", "bodyweight", 1, "core",
       (), supported=True, cues=("کمر به زمین چسبیده و حرکت آرام.",)),
    _e("bw_bird_dog", "برد داگ", "core", "core", "bodyweight", 1, "core",
       (), supported=True, cues=("تعادل بدون چرخش لگن.",)),
    _e("bw_hollow_hold", "هالو هولد", "core", "core", "bodyweight", 2, "core",
       (), supported=True, measure="time", cues=("کمر به زمین و شانه‌ها کمی بالا.",)),
    _e("bw_hanging_knee_raise", "بالا آوردن زانو روی میله", "core", "core", "barbell", 3, "core",
       (), cues=("بدون تاب دادن و با انقباض شکم.",)),
    _e("db_farmer_carry", "راه رفتن با دمبل", "core", "core", "dumbbells", 1, "core",
       ("back",), measure="distance", cues=("تنه عمود، شانه پایین و قدم‌های کوتاه.",)),
    _e("db_suitcase_carry", "راه رفتن تک‌دست با دمبل", "core", "core", "dumbbells", 1, "core",
       ("back",), measure="distance", cues=("بدون خم شدن به یک طرف و تنفس آرام.",)),
    _e("bb_front_rack_carry", "راه رفتن با هالتر در فرانت رک", "core", "core", "barbell", 2, "core",
       ("back",), measure="distance", cues=("آرنج بالا و تنه عمود.",)),
    _e("bb_rollout", "رول‌اوت هالتر", "core", "core", "barbell", 3, "core",
       (), supported=True, cues=("شکم سفت و بدون افتادن کمر.",)),
    _e("machine_pallof_press", "پالوف پرس", "core", "core", "machines", 1, "core",
       (), cues=("مقاومت در برابر چرخش و تنفس آرام.",)),
    _e("machine_ab_crunch", "کرانچ دستگاه", "core", "core", "machines", 1, "core",
       (), supported=True, cues=("دامنهٔ کوتاه و کنترل‌شده.",)),

    # ------------------------------------------------------------- leg curl
    _e("bw_slider_leg_curl", "لگ کرل با حوله", "leg_curl", "hamstrings", "bodyweight", 2, "isolation",
       (), supported=True, cues=("لگن بالا و کشیدن پاشنه به سمت باسن.",)),
    _e("bw_nordic_curl", "نوردیک کرل", "leg_curl", "hamstrings", "bodyweight", 3, "isolation",
       (), cues=("حرکت آهسته و با کمک دست در صورت نیاز.",)),
    _e("db_leg_curl", "لگ کرل با دمبل", "leg_curl", "hamstrings", "dumbbells", 2, "isolation",
       (), supported=True, cues=("دمبل بین پاها و لگن ثابت.",)),
    _e("machine_leg_curl", "لگ کرل دستگاه", "leg_curl", "hamstrings", "machines", 1, "isolation",
       (), supported=True, cues=("لگن روی صندلی و دامنهٔ کامل.",)),
    _e("machine_seated_leg_curl", "لگ کرل نشسته", "leg_curl", "hamstrings", "machines", 1, "isolation",
       (), supported=True, cues=("بدون تاب و با مکث کوتاه.",)),

    # --------------------------------------------------------- leg extension
    _e("bw_band_leg_extension", "باز کردن زانو با کش", "leg_extension", "quads", "bodyweight", 1, "isolation",
       (), supported=True, cues=("باز کردن کنترل‌شده و مکث در بالا.",)),
    _e("bw_sissy_squat", "سیسی اسکوات", "leg_extension", "quads", "bodyweight", 3, "isolation",
       (), cues=("زانو جلو و بدن در یک خط؛ با تکیه‌گاه شروع کن.",)),
    _e("machine_leg_extension", "جلو پا دستگاه", "leg_extension", "quads", "machines", 1, "isolation",
       (), supported=True, cues=("لگن ثابت و باز کردن کنترل‌شده.",)),
    # ------------------------------------------- added in the precision pass
    # Every pattern already had a bodyweight option; these thicken the thinnest
    # ones so a person with no equipment and a sore joint still has a second and a
    # third choice instead of one. Names and cues are written here, not copied.
    _e("bw_scap_pull", "کشش کتف از حالت آویزان", "vertical_pull", "back", "bodyweight", 2, "compound",
       ("biceps",), cues=("شانه‌ها را از گوش دور کن و بدن را بدون تاب دادن بالا بکش.",)),
    _e("bw_prone_ytw", "حرکت Y-T-W دمر", "rear_delt", "shoulders", "bodyweight", 1, "isolation",
       ("back",), supported=True, cues=("دست‌ها کشیده و دامنهٔ کوچک؛ کیفیت مهم‌تر از ارتفاع است.",)),
    _e("bw_side_lying_raise", "بلند کردن دست از پهلو خوابیده", "lateral_raise", "shoulders", "bodyweight", 1, "isolation",
       (), supported=True, cues=("تنه ثابت، آرنج کمی خم و دامنهٔ بدون درد.",)),
    _e("bw_wall_pushdown", "پشت بازو با دیوار", "triceps", "triceps", "bodyweight", 1, "isolation",
       (), cues=("کف دست روی دیوار و آرنج فقط در یک صفحه خم و راست شود.",)),
    _e("bw_incline_curl", "جلو بازو با کشش بدن به عقب", "biceps", "biceps", "bodyweight", 2, "isolation",
       (), cues=("بدن کمی عقب، آرنج ثابت و کنترل در برگشت.",)),
    _e("bw_single_leg_calf", "ساق تک‌پا روی پله", "calf", "calves", "bodyweight", 1, "isolation",
       (), cues=("پنجه روی لبه، پایین آمدن آهسته و تعادل با یک دست روی دیوار.",)),
    _e("bw_sliding_leg_curl", "جمع کردن پا با حوله", "leg_curl", "hamstrings", "bodyweight", 2, "isolation",
       ("glutes",), supported=True, cues=("لگن بالا بماند و پاشنه روی زمین بلغزد.",)),
    _e("bw_sit_to_stand", "بلند شدن از صندلی", "squat", "quads", "bodyweight", 1, "compound",
       ("glutes", "core"), cues=("زانو روی پنجه نرود و بلند شدن آهسته باشد.",)),

)

#: Fast lookup used by the generator.
EXERCISE_BY_ID = {item.id: item for item in EXERCISES}

#: Fast lookup used by the generator.
EXERCISE_BY_ID = {item.id: item for item in EXERCISES}
