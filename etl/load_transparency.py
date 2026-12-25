import os
import re
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import psycopg
from dotenv import load_dotenv

load_dotenv()

# Map academic year variations to a unified format across all reports
ACADEMIC_YEAR_MAP = {
    "תשפה": 'תשפ"ה - 2025',
    "תשפה - 2025": 'תשפ"ה - 2025',
    'תשפ"ה': 'תשפ"ה - 2025',
    'תשפ"ה - 2025': 'תשפ"ה - 2025',
    "תשפד": 'תשפ"ד - 2024',
    "תשפד - 2024": 'תשפ"ד - 2024',
    'תשפ"ד': 'תשפ"ד - 2024',
    'תשפ"ד - 2024': 'תשפ"ד - 2024',
}


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Strip leading/trailing whitespace and collapse double spaces in column names."""
    df = df.copy()
    df.columns = [re.sub(r"\s+", " ", str(c).strip()) for c in df.columns]
    return df


def normalize_symbol_id(val: Any) -> Optional[str]:
    """Normalize institution symbol ID to a 6-digit string with leading zeros."""
    if pd.isna(val):
        return None
    s = str(val).strip()
    if s.endswith(".0"):
        s = s[:-2]
    digits = re.sub(r"\D", "", s)
    return digits.zfill(6) if digits else None


def normalize_year(val: Any) -> Optional[str]:
    """Standardize the academic year format between the budget and educational picture reports."""
    if pd.isna(val):
        return None
    s = re.sub(r"\s+", " ", str(val).strip())
    return ACADEMIC_YEAR_MAP.get(s, s)


def to_int(val: Any) -> Optional[int]:
    if pd.isna(val) or str(val).strip() in ("", "-", "לא רלוונטי לשנה זו"):
        return None
    return int(round(float(val)))


def to_float(val: Any, round_digits: int = 2) -> Optional[float]:
    if pd.isna(val) or str(val).strip() in ("", "-", "לא רלוונטי לשנה זו"):
        return None
    return round(float(val), round_digits)


def to_pct_from_ratio(val: Any) -> Optional[float]:
    """Convert percentages stored as ratios (0-1) to a 0-100 scale."""
    num = to_float(val, round_digits=6)
    return round(num * 100.0, 2) if num is not None else None


def to_str(val: Any) -> Optional[str]:
    if pd.isna(val):
        return None
    s = str(val).strip()
    return s if s not in ("", "-") else None


def load_budget_report(conn: psycopg.Connection, excel_path: str) -> int:
    """
    Load the 'Shkifut Education - Budget Reports' Excel file into:
    1. institutions (preserves existing address, latitude, longitude, and website_url)
    2. annual_transparency_metrics
    """
    df = clean_columns(pd.read_excel(excel_path))
    rows_processed = 0

    with conn.cursor() as cur:
        for _, row in df.iterrows():
            symbol_id = normalize_symbol_id(row.get("סמל מוסד"))
            academic_year = normalize_year(row.get("שנת לימודים"))
            if not symbol_id or not academic_year:
                continue

            # 1. Upsert into institutions (keep existing geolocation and website fields)
            cur.execute(
                """
                INSERT INTO institutions (
                    symbol_id, name, city, education_stage,
                    sector, supervision_type, legal_status, status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol_id) DO UPDATE SET
                    name = COALESCE(EXCLUDED.name, institutions.name),
                    city = COALESCE(EXCLUDED.city, institutions.city),
                    education_stage = COALESCE(EXCLUDED.education_stage, institutions.education_stage),
                    sector = COALESCE(EXCLUDED.sector, institutions.sector),
                    supervision_type = COALESCE(EXCLUDED.supervision_type, institutions.supervision_type),
                    legal_status = COALESCE(EXCLUDED.legal_status, institutions.legal_status),
                    status = COALESCE(EXCLUDED.status, institutions.status),
                    updated_at = CURRENT_TIMESTAMP;
                """,
                (
                    symbol_id,
                    to_str(row.get("שם מוסד")),
                    to_str(row.get("שם רשות")),
                    to_str(row.get("שלב חינוך במוסד")),
                    to_str(row.get("מגזר")),
                    to_str(row.get("סוג פיקוח")),
                    to_str(row.get("מעמד משפטי")),
                    to_str(row.get("סטטוס מוסד")),
                ),
            )

            # 2. Upsert into annual_transparency_metrics
            cur.execute(
                """
                INSERT INTO annual_transparency_metrics (
                    symbol_id, academic_year, socio_economic_group, nurturing_quintile,
                    students_regular, students_special_ed, classes_regular, classes_special_ed,
                    avg_class_size_excl_special, avg_class_size_incl_special,
                    total_budget_ils, gefen_budget_ils, notes
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol_id, academic_year) DO UPDATE SET
                    socio_economic_group = EXCLUDED.socio_economic_group,
                    nurturing_quintile = EXCLUDED.nurturing_quintile,
                    students_regular = EXCLUDED.students_regular,
                    students_special_ed = EXCLUDED.students_special_ed,
                    classes_regular = EXCLUDED.classes_regular,
                    classes_special_ed = EXCLUDED.classes_special_ed,
                    avg_class_size_excl_special = EXCLUDED.avg_class_size_excl_special,
                    avg_class_size_incl_special = EXCLUDED.avg_class_size_incl_special,
                    total_budget_ils = EXCLUDED.total_budget_ils,
                    gefen_budget_ils = EXCLUDED.gefen_budget_ils,
                    notes = EXCLUDED.notes,
                    updated_at = CURRENT_TIMESTAMP;
                """,
                (
                    symbol_id,
                    academic_year,
                    to_str(row.get("חמשון לחישוב ממוצעים")),
                    to_str(row.get("חמשון טיפוח")),
                    to_int(row.get("מספר תלמידים בפועל חינוך רגיל")),
                    to_int(row.get("מספר תלמידים בפועל חינוך מיוחד")),
                    to_int(row.get("מס' כיתות חינוך רגיל")),
                    to_int(row.get("מס' כיתות חינוך מיוחד")),
                    to_float(row.get("ממוצע תל בכיתה - ללא חינוך מיוחד כיתות,מוסדות")),
                    to_float(row.get("ממוצע תל בכיתה - כולל מוסדות ח.מיוחד")),
                    to_float(row.get('סה"כ תקציב שכר ותשלומים - ללא קורונה')),
                    to_float(row.get('תקציב גפ"ן')),
                    to_str(row.get("הערות")),
                ),
            )
            rows_processed += 1

    conn.commit()
    return rows_processed


def load_educational_picture(conn: psycopg.Connection, excel_path: str) -> int:
    """
    Load the 'Shkifut Education - Institutional Educational Picture' Excel file into:
    annual_educational_picture
    """
    df = clean_columns(pd.read_excel(excel_path))
    rows_processed = 0

    with conn.cursor() as cur:
        for _, row in df.iterrows():
            symbol_id = normalize_symbol_id(row.get("סמל מוסד"))
            academic_year = normalize_year(row.get("שנת לימודים"))
            if not symbol_id or not academic_year:
                continue

            # Ensure the institution row exists even if this report runs before the budget report
            cur.execute(
                """
                INSERT INTO institutions (symbol_id, name, city, sector, supervision_type)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (symbol_id) DO NOTHING;
                """,
                (
                    symbol_id,
                    to_str(row.get("שם מוסד")),
                    to_str(row.get("שם רשות")),
                    to_str(row.get("מגזר")),
                    to_str(row.get("סוג פיקוח")),
                ),
            )

            cur.execute(
                """
                INSERT INTO annual_educational_picture (
                    symbol_id, academic_year, institution_structure, grade_from, grade_to,
                    total_teachers, median_teaching_tenure, teachers_masters_plus_pct,
                    gifted_classes, lev_iyuni_classes, tech_edu_students_pct, olim_students_pct,
                    inclusion_personal_basket_pct, persistence_pct, persistence_peers_pct,
                    dropout_total_pct, dropout_total_peers_pct, dropout_jh_pct, dropout_hs_pct,
                    accommodations_district_pct, accommodations_school_pct
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s
                )
                ON CONFLICT (symbol_id, academic_year) DO UPDATE SET
                    institution_structure = EXCLUDED.institution_structure,
                    grade_from = EXCLUDED.grade_from,
                    grade_to = EXCLUDED.grade_to,
                    total_teachers = EXCLUDED.total_teachers,
                    median_teaching_tenure = EXCLUDED.median_teaching_tenure,
                    teachers_masters_plus_pct = EXCLUDED.teachers_masters_plus_pct,
                    gifted_classes = EXCLUDED.gifted_classes,
                    lev_iyuni_classes = EXCLUDED.lev_iyuni_classes,
                    tech_edu_students_pct = EXCLUDED.tech_edu_students_pct,
                    olim_students_pct = EXCLUDED.olim_students_pct,
                    inclusion_personal_basket_pct = EXCLUDED.inclusion_personal_basket_pct,
                    persistence_pct = EXCLUDED.persistence_pct,
                    persistence_peers_pct = EXCLUDED.persistence_peers_pct,
                    dropout_total_pct = EXCLUDED.dropout_total_pct,
                    dropout_total_peers_pct = EXCLUDED.dropout_total_peers_pct,
                    dropout_jh_pct = EXCLUDED.dropout_jh_pct,
                    dropout_hs_pct = EXCLUDED.dropout_hs_pct,
                    accommodations_district_pct = EXCLUDED.accommodations_district_pct,
                    accommodations_school_pct = EXCLUDED.accommodations_school_pct,
                    updated_at = CURRENT_TIMESTAMP;
                """,
                (
                    symbol_id,
                    academic_year,
                    to_str(row.get("מבנה מוסד")),
                    to_str(row.get("משכבה")),
                    to_str(row.get("עד שכבה")),
                    to_int(row.get("סך מורים")),
                    to_float(row.get("חציון ותק הוראה"), round_digits=1),
                    to_pct_from_ratio(row.get("שיעור המורים בעלי תואר שני ומעלה")),
                    to_int(row.get("כיתות מחוננים")),
                    to_int(row.get("כיתות לב עיוני")),
                    to_pct_from_ratio(row.get("שיעור התלמידים בחינוך הטכנולוגי")),
                    to_pct_from_ratio(row.get("שיעור התלמידים עולים")),
                    # This column is already on a 0-100 scale in the source Excel file
                    to_float(row.get("שיעור תלמידים בכיתה רגילה עם סל אישי (שילוב)")),
                    to_pct_from_ratio(row.get("אחוז התמדה")),
                    to_pct_from_ratio(row.get("אחוז התמדה -קבוצת הדומים")),
                    to_pct_from_ratio(row.get("אחוז נשירה")),
                    to_pct_from_ratio(row.get("אחוז נשירה-קבוצת הדומים")),
                    to_pct_from_ratio(row.get('אחוז נשירה חט"ב')),
                    to_pct_from_ratio(row.get('אחוז נשירה חט"ע')),
                    to_pct_from_ratio(row.get("שיעור התאמות ועדה מחוזית")),
                    to_pct_from_ratio(row.get("שיעור התאמות מוסדיות")),
                ),
            )
            rows_processed += 1

    conn.commit()
    return rows_processed


def main() -> None:
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("Missing DATABASE_URL in .env file")

    base_dir = Path(__file__).resolve().parent.parent
    raw_shkifut = base_dir / "data" / "raw" / "shkifut_education_gov_il"
    budget_file = raw_shkifut / "shkifut_education_gov_il__budget_2025.xlsx"
    picture_file = raw_shkifut / "shkifut_education_gov_il__educational_picture_2025.xlsx"

    with psycopg.connect(db_url) as conn:
        if budget_file.exists():
            count = load_budget_report(conn, str(budget_file))
            print(f"[OK] {budget_file.name} loaded: {count} rows processed.")
        else:
            print(f"[SKIP] File not found: {budget_file}")

        if picture_file.exists():
            count = load_educational_picture(conn, str(picture_file))
            print(f"[OK] {picture_file.name} loaded: {count} rows processed.")
        else:
            print(f"[SKIP] File not found: {picture_file}")


if __name__ == "__main__":
    main()
