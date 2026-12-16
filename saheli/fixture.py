"""Offline integration fixture. This generated file must never be described as Chicago data."""
from .core import db,quote
def generate(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    with db() as c:
        c.execute(f"""COPY (
          SELECT i AS "ID",strftime(TIMESTAMP '2021-12-31'+(i//100)::INTEGER*INTERVAL 1 DAY,
              '%m/%d/%Y %I:%M:%S %p') AS "Date",
              '06/01/2025 12:00:00 PM' AS "Updated On", i%77+1 AS "Community Area",
              hash(i,90)%100 < 5+i%77 AS "Domestic"
          FROM range(0,121801) t(i)
        ) TO {quote(path)} (FORMAT CSV,HEADER)""")
