-- Route efficiency by Amazon's route quality score: distance vs a greedy nearest-neighbour tour, zone re-entries
-- and distance per stop. Distances are straight-line (the subset has no travel-time matrix).

with routes as (

    select *
    from read_parquet('data/marts/fact_routes.parquet')

)

select
    route_score,
    count(*) as routes,
    round(median(stops), 0) as median_stops,
    round(median(sequence_deviation), 4) as median_sequence_deviation,
    round(avg(excess_zone_switches), 2) as avg_excess_zone_switches,
    round(median(km_per_stop), 3) as median_km_per_stop,
    round(median(minutes_per_stop), 2) as median_minutes_per_stop
from routes
group by route_score
order by route_score
