"""Render a Coach v1 program as a Persian Markdown document."""
from __future__ import annotations

from posture_ai.lab.program.contracts import Program, ProgramStatus
from posture_ai.lab.program.text import fa_digits, fa_number


def _cell(value: object) -> str:
    return str(value).replace("|", "/")


def render_program_markdown_fa(program: Program) -> str:
    lines: list[str] = []
    lines.append("# برنامهٔ تمرینی — نسخهٔ ۱")
    lines.append("")
    lines.append(f"> {program.notice_fa}")
    lines.append("")
    lines.append("## ۱. خلاصه")
    lines.append("")
    lines.append(f"- هدف: {program.as_dict()['goal_label_fa']}")
    lines.append(f"- سطح: {program.as_dict()['experience_label_fa']}")
    lines.append(f"- تجهیزات: {program.as_dict()['equipment_label_fa']}")
    lines.append(f"- روزهای تمرین: {fa_digits(program.days_per_week)} روز در هفته")
    lines.append(f"- زمان هر جلسه: حدود {fa_digits(program.session_minutes)} دقیقه")
    lines.append(f"- تقسیم‌بندی: {program.split_name_fa}")
    lines.append(f"- شناسهٔ برنامه: `{program.program_id}`")
    lines.append(f"- وضعیت: {program.status_label_fa}")
    if program.week_label_fa:
        lines.append(f"- هفتهٔ برنامه: {program.week_label_fa}")
    if program.cycle_weeks > 1:
        lines.append(
            f"- چرخه: {fa_digits(program.cycle_weeks)} هفته — این برگه هفتهٔ "
            f"{fa_digits(program.week_index)} از {fa_digits(program.cycle_weeks)} است."
        )
    lines.append("")
    if program.week_note_fa:
        lines.append(f"> {program.week_note_fa}")
        lines.append("")

    lines.append("## ۲. وضعیت ایمنی")
    lines.append("")
    if program.is_withheld:
        lines.append("این برنامه **صادر نشد**. دلیل‌ها:")
        lines.append("")
        for item in program.withheld_reason_fa:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("گام‌های پیشنهادی:")
        lines.append("")
        for item in program.withheld_actions_fa:
            lines.append(f"- {item}")
        lines.append("")
    else:
        for item in program.safety_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.preferences_fa:
        lines.append("## ۲.۵. تنظیم‌های خودت")
        lines.append("")
        for item in program.preferences_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.schedule_fa:
        lines.append("## ۲.۶. چیدمان هفته")
        lines.append("")
        for item in program.schedule_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.adjustment_fa:
        lines.append("## ۲.۹. تنظیم چرخهٔ بعد")
        lines.append("")
        for item in program.adjustment_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.readiness_fa:
        lines.append("## ۲.۸. آمادگی امروز")
        lines.append("")
        for item in program.readiness_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.loads_fa:
        lines.append("## ۲.۷. بار و پیشرفت")
        lines.append("")
        for item in program.loads_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.days:
        lines.append("## ۳. برنامهٔ هفتگی")
        lines.append("")
        for day_idx, day in enumerate(program.days, start=1):
            lines.append(f"### روز {fa_digits(day_idx)} — {day.name_fa} ({day.focus_label_fa})")
            lines.append("")
            lines.append("| حرکت | ست | تکرار | RPE | استراحت | نکتهٔ فنی |")
            lines.append("|---|---|---|---|---|---|")
            for exercise in day.exercises:
                lines.append(
                    "| {name} | {sets} | {reps} | {rpe} | {rest} ثانیه | {note} |".format(
                        name=_cell(exercise.name_fa),
                        sets=fa_digits(exercise.sets),
                        reps=_cell(exercise.reps_fa),
                        rpe=fa_digits(exercise.rpe),
                        rest=fa_digits(exercise.rest_seconds),
                        note=_cell(exercise.note_fa),
                    )
                )
            lines.append("")
            lines.append(
                f"زمان تقریبی این جلسه: {fa_digits(day.estimated_minutes)} دقیقه · "
                f"مجموع ست‌ها: {fa_digits(day.total_sets)}"
            )
            lines.append("")

    if program.weekly_volume:
        lines.append("## ۴. حجم هفتگی مستقیم")
        lines.append("")
        lines.append("| گروه عضلانی | ست در هفته |")
        lines.append("|---|---|")
        for row in program.weekly_volume:
            lines.append(f"| {row.label_fa} | {fa_digits(fa_number(row.sets, digits=1))} |")
        lines.append("")
        lines.append(
            "این اعداد فقط ست‌های مستقیم را می‌شمارند؛ ست‌های کمکی در حرکت‌های مرکب جدا حساب نشده‌اند."
        )
        lines.append("")

    if program.warmup_fa:
        lines.append("## ۵. گرم کردن و سرد کردن")
        lines.append("")
        for item in program.warmup_fa:
            lines.append(f"- {item}")
        lines.append("")

    if program.progression_fa:
        lines.append("## ۶. نحوهٔ پیشرفت و دلود")
        lines.append("")
        for item in program.progression_fa:
            lines.append(f"- {item}")
        lines.append("")

    lines.append("## ۷. بافت پاسچر (بدون ادعای اصلاح)")
    lines.append("")
    if program.posture_used:
        lines.append("دادهٔ پاسچر فقط برای انتخاب متغیرهای تمرین استفاده شد، نه برای درمان.")
    else:
        lines.append("دادهٔ پاسچر مبنای تغییر برنامه قرار نگرفت.")
    lines.append("")
    for item in program.posture_fa:
        lines.append(f"- {item}")
    lines.append("")

    if program.notes_fa:
        lines.append("## ۸. یادداشت‌های اجرایی")
        lines.append("")
        for item in program.notes_fa:
            lines.append(f"- {item}")
        lines.append("")

    lines.append("## ۹. محدودیت‌ها")
    lines.append("")
    for item in program.limitations_fa:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "این سند با موتور قاعده‌محور Coach v1 "
        f"(`{program.version}`) ساخته شده و ابزار پزشکی نیست."
    )
    lines.append("")
    return "\n".join(lines)


def status_is_withheld(program: Program) -> bool:
    return program.status is ProgramStatus.WITHHELD_FOR_SAFETY


def render_program_html_fa(program: Program, *, person_label_fa: str = "") -> str:
    """A print-ready RTL fragment for the program (no external assets).

    The same rules as the Markdown report: every number carries its unit, a
    withheld program shows the referral instead of exercises, and the notice is
    printed with the document.
    """
    from html import escape

    title = "برنامهٔ تمرینی — " + (person_label_fa or "پروندهٔ پاسچر")
    parts = [
        '<section class="program" dir="rtl">',
        f"<h2>{escape(title)}</h2>",
        f'<p class="muted">{escape(program.notice_fa)}</p>',
        f'<p><b>وضعیت:</b> {escape(program.status_label_fa)}</p>',
    ]
    if program.week_label_fa:
        parts.append(f'<p><b>هفته:</b> {escape(program.week_label_fa)}</p>')
    if program.week_note_fa:
        parts.append(f'<p class="muted">{escape(program.week_note_fa)}</p>')
    if program.is_withheld:
        parts.append("<h3>برنامه صادر نشد</h3>")
        parts.append(
            '<ul>' + "".join(f"<li>{escape(line)}</li>" for line in program.withheld_reason_fa) + "</ul>"
        )
        if program.withheld_actions_fa:
            parts.append("<h3>مسیر درست اقدام</h3>")
            parts.append(
                '<ul>' + "".join(f"<li>{escape(line)}</li>" for line in program.withheld_actions_fa) + "</ul>"
            )
    if program.preferences_fa:
        parts.append("<h3>تنظیم‌های خودت</h3>")
        parts.append(
            '<ul class="muted">'
            + "".join(f"<li>{escape(line)}</li>" for line in program.preferences_fa)
            + "</ul>"
        )
    if program.schedule_fa:
        parts.append("<h3>چیدمان هفته</h3>")
        parts.append(
            '<ul class="muted">'
            + "".join(f"<li>{escape(line)}</li>" for line in program.schedule_fa)
            + "</ul>"
        )
    if program.adjustment_fa:
        parts.append("<h3>تنظیم چرخهٔ بعد</h3>")
        parts.append(
            '<ul class="muted">'
            + "".join(f"<li>{escape(line)}</li>" for line in program.adjustment_fa)
            + "</ul>"
        )
    if program.readiness_fa:
        parts.append("<h3>آمادگی امروز</h3>")
        parts.append(
            '<ul class="muted">'
            + "".join(f"<li>{escape(line)}</li>" for line in program.readiness_fa)
            + "</ul>"
        )
    if program.loads_fa:
        parts.append("<h3>بار و پیشرفت</h3>")
        parts.append(
            '<ul class="muted">'
            + "".join(f"<li>{escape(line)}</li>" for line in program.loads_fa)
            + "</ul>"
        )
    for day in program.days:
        parts.append(f"<h3>{escape(day.name_fa)} <span class='muted'>({escape(day.focus_label_fa)})</span></h3>")
        parts.append(
            "<table><thead><tr><th>حرکت</th><th>ست</th><th>تکرار</th><th>RPE</th>"
            "<th>استراحت</th><th>یادداشت</th></tr></thead><tbody>"
        )
        for item in day.exercises:
            parts.append(
                "<tr>"
                f"<td>{escape(item.name_fa)}</td>"
                f"<td class='n'>{item.sets}</td>"
                f"<td>{escape(item.reps_fa)}</td>"
                f"<td class='n'>{item.rpe}</td>"
                f"<td class='n'>{item.rest_seconds} ثانیه</td>"
                f"<td class='muted'>{escape(item.note_fa)}</td>"
                "</tr>"
            )
        parts.append("</tbody></table>")
    for heading, lines in (
        ("گرم‌کردن", program.warmup_fa),
        ("پیشرفت", program.progression_fa),
        ("ایمنی", program.safety_fa),
        ("بافت پاسچر", program.posture_fa),
        ("تمرین‌های اصلاحی", program.corrective_fa),
        ("از پرونده", program.dossier_fa),
        ("ارجاع", program.dossier_referral_fa),
        ("پیشنهاد مسیر ورزشی", program.talent_fa),
        ("محدودیت‌ها", program.limitations_fa),
        ("یادداشت‌ها", program.notes_fa),
    ):
        if not lines:
            continue
        parts.append(f"<h3>{escape(heading)}</h3>")
        parts.append("<ul>" + "".join(f"<li>{escape(line)}</li>" for line in lines) + "</ul>")
    parts.append(f"<p class='muted'>شناسهٔ برنامه: {escape(program.program_id)}</p>")
    parts.append("</section>")
    return "\n".join(parts)
