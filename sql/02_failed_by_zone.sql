-- Failed deliveries (attempted or rejected) by zone prefix (e.g. "D-3" groups zones "D-3.1A" ... "D-3.3E").
-- Single zones hold a median of 12 packages, far too few to rank on a 0.8% failure rate, so they are pooled.

with prefixes as (

    select
        station_code,
        zone_prefix,
        count(*) as zones,
        sum(packages) as packages,
        sum(failed_packages) as failed_packages
    from read_parquet('data/marts/zone_summary.parquet')
    group by all
    having sum(packages) >= 300

),

ranked as (

    select *, failed_packages / packages as failed_rate, rank() over (order by failed_packages / packages desc) as failure_rank
    from prefixes

)

select
    station_code,
    zone_prefix,
    zones,
    packages,
    failed_packages,
    round(failed_rate, 4) as failed_rate,
    failure_rank
from ranked
where failure_rank <= 12
order by failure_rank
