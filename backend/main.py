from datetime import datetime
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from psycopg import Connection

from backend.database import get_connection


class SchoolResponse(BaseModel):
    symbol_id: str
    name: str
    city: str
    address: str | None
    latitude: float | None
    longitude: float | None
    website_url: str | None
    education_stage: str | None
    sector: str | None
    supervision_type: str | None
    legal_status: str | None
    status: str | None
    institution_updated_at: datetime | None
    transparency_metrics_id: int
    academic_year: str
    socio_economic_group: str | None
    nurturing_quintile: str | None
    students_regular: int | None
    students_special_ed: int | None
    total_students: int
    classes_regular: int | None
    classes_special_ed: int | None
    avg_class_size_excl_special: float | None
    avg_class_size_incl_special: float | None
    total_budget_ils: float | None
    budget_per_student: float | None
    gefen_budget_ils: float | None
    notes: str | None
    transparency_metrics_updated_at: datetime | None
    educational_picture_id: int
    institution_structure: str | None
    grade_from: str | None
    grade_to: str | None
    total_teachers: int | None
    median_teaching_tenure: float | None
    teachers_masters_plus_pct: float | None
    gifted_classes: int | None
    lev_iyuni_classes: int | None
    tech_edu_students_pct: float | None
    olim_students_pct: float | None
    inclusion_personal_basket_pct: float | None
    persistence_pct: float | None
    persistence_peers_pct: float | None
    dropout_total_pct: float | None
    dropout_total_peers_pct: float | None
    dropout_jh_pct: float | None
    dropout_hs_pct: float | None
    accommodations_district_pct: float | None
    accommodations_school_pct: float | None
    educational_picture_updated_at: datetime | None


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SCHOOLS_QUERY = """
WITH filters AS (
    SELECT
        %s::text[] AS symbol_ids,
        %s::varchar AS academic_year,
        %s::varchar AS city,
        %s::varchar AS sector,
        %s::varchar AS supervision_type
),
latest_records AS (
    SELECT DISTINCT ON (i.symbol_id)
        i.symbol_id,
        i.name,
        i.city,
        i.address,
        i.latitude,
        i.longitude,
        i.website_url,
        i.education_stage,
        i.sector,
        i.supervision_type,
        i.legal_status,
        i.status,
        i.updated_at AS institution_updated_at,
        tm.id AS transparency_metrics_id,
        tm.academic_year,
        tm.socio_economic_group,
        tm.nurturing_quintile,
        tm.students_regular,
        tm.students_special_ed,
        COALESCE(tm.students_regular, 0)
            + COALESCE(tm.students_special_ed, 0) AS total_students,
        tm.classes_regular,
        tm.classes_special_ed,
        tm.avg_class_size_excl_special,
        tm.avg_class_size_incl_special,
        tm.total_budget_ils,
        ROUND(
            tm.total_budget_ils / NULLIF(
                COALESCE(tm.students_regular, 0)
                    + COALESCE(tm.students_special_ed, 0),
                0
            ),
            2
        ) AS budget_per_student,
        tm.gefen_budget_ils,
        tm.notes,
        tm.updated_at AS transparency_metrics_updated_at,
        ep.id AS educational_picture_id,
        ep.institution_structure,
        ep.grade_from,
        ep.grade_to,
        ep.total_teachers,
        ep.median_teaching_tenure,
        ep.teachers_masters_plus_pct,
        ep.gifted_classes,
        ep.lev_iyuni_classes,
        ep.tech_edu_students_pct,
        ep.olim_students_pct,
        ep.inclusion_personal_basket_pct,
        ep.persistence_pct,
        ep.persistence_peers_pct,
        ep.dropout_total_pct,
        ep.dropout_total_peers_pct,
        ep.dropout_jh_pct,
        ep.dropout_hs_pct,
        ep.accommodations_district_pct,
        ep.accommodations_school_pct,
        ep.updated_at AS educational_picture_updated_at
    FROM institutions AS i
    JOIN annual_transparency_metrics AS tm
        ON tm.symbol_id = i.symbol_id
    JOIN annual_educational_picture AS ep
        ON ep.symbol_id = i.symbol_id
        AND ep.academic_year = tm.academic_year
    CROSS JOIN filters AS f
    WHERE (f.symbol_ids IS NULL OR i.symbol_id = ANY(f.symbol_ids))
        AND (f.academic_year IS NULL OR tm.academic_year = f.academic_year)
        AND (f.city IS NULL OR i.city = f.city)
        AND (f.sector IS NULL OR i.sector = f.sector)
        AND (f.supervision_type IS NULL OR i.supervision_type = f.supervision_type)
    ORDER BY
        i.symbol_id,
        substring(tm.academic_year FROM '([0-9]{4})$')::integer DESC NULLS LAST,
        tm.academic_year DESC
)
SELECT *
FROM latest_records
ORDER BY name, symbol_id
"""


def fetch_schools(
    connection: Connection,
    *,
    symbol_ids: Optional[list[str]] = None,
    academic_year: Optional[str] = None,
    city: Optional[str] = None,
    sector: Optional[str] = None,
    supervision_type: Optional[str] = None,
) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(
            SCHOOLS_QUERY,
            (symbol_ids, academic_year, city, sector, supervision_type),
        )
        return cursor.fetchall()


def normalize_symbol_id(value: str) -> str:
    symbol_id = value.strip()
    if not symbol_id.isascii() or not symbol_id.isdigit() or len(symbol_id) > 6:
        raise HTTPException(
            status_code=422,
            detail="Institution IDs must contain between one and six digits.",
        )
    return symbol_id.zfill(6)


@app.get("/schools", response_model=list[SchoolResponse])
def list_schools(
    academic_year: Optional[str] = None,
    city: Optional[str] = None,
    sector: Optional[str] = None,
    supervision_type: Optional[str] = None,
    connection: Connection = Depends(get_connection),
) -> list[dict[str, Any]]:
    return fetch_schools(
        connection,
        academic_year=academic_year,
        city=city,
        sector=sector,
        supervision_type=supervision_type,
    )


@app.get("/schools/compare", response_model=list[SchoolResponse])
def compare_schools(
    ids: str = Query(..., description="Comma-separated institution IDs"),
    academic_year: Optional[str] = None,
    connection: Connection = Depends(get_connection),
) -> list[dict[str, Any]]:
    if not ids.strip():
        raise HTTPException(status_code=422, detail="At least one institution ID is required.")

    requested_ids = [
        normalize_symbol_id(value)
        for value in ids.split(",")
    ]

    unique_ids = list(dict.fromkeys(requested_ids))
    records = fetch_schools(
        connection,
        symbol_ids=unique_ids,
        academic_year=academic_year,
    )
    records_by_id = {record["symbol_id"]: record for record in records}
    return [records_by_id[symbol_id] for symbol_id in unique_ids if symbol_id in records_by_id]


@app.get("/schools/{symbol_id}", response_model=SchoolResponse)
def get_school(
    symbol_id: str,
    connection: Connection = Depends(get_connection),
) -> dict[str, Any]:
    normalized_id = normalize_symbol_id(symbol_id)
    records = fetch_schools(connection, symbol_ids=[normalized_id])
    if not records:
        raise HTTPException(status_code=404, detail="School not found.")
    return records[0]
