-- Planned service time per stop by number of packages and time-window status: the raw pattern behind the
-- regression in notebook 02.

with stops as (

    select packages_band, has_time_window, service_s
    from read_parquet('data/marts/fact_stops.parquet')
    where packages > 0

)

select
    packages_band,
    has_time_window,
    count(*) as stops,
    round(median(service_s), 0) as median_service_s,
    round(avg(service_s), 0) as avg_service_s
from stops
group by all
order by packages_band, has_time_window
