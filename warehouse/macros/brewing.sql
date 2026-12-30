{# Brewing formulas as reusable SQL, mirroring src/brewday/calcs.py #}

{% macro abv(og, fg) -%}
    round(({{ og }} - {{ fg }}) * 131.25, 2)
{%- endmacro %}

{% macro gravity_points(sg) -%}
    (({{ sg }} - 1.0) * 1000.0)
{%- endmacro %}

{% macro apparent_attenuation_pct(og, fg) -%}
    round(100.0 * ({{ og }} - {{ fg }}) / ({{ og }} - 1.0), 1)
{%- endmacro %}

{% macro keg_pints(volume_gal) -%}
    case when {{ volume_gal }} is not null
         then floor(greatest({{ volume_gal }} - {{ var('keg_loss_gal') }}, 0) * 128 / {{ var('pour_oz') }})
    end
{%- endmacro %}

{% macro srm_morey(mcu) -%}
    case when {{ mcu }} > 0 then round(1.4922 * power({{ mcu }}, 0.6859), 1) else 0 end
{%- endmacro %}

{% macro attenuation_status(actual_pct, low_pct, high_pct) -%}
    {#- Mirrors calcs.attenuation_status: below / within / above the yeast's published range -#}
    case
        when {{ actual_pct }} is null or {{ low_pct }} is null then null
        when {{ actual_pct }} < {{ low_pct }} then 'below'
        when {{ actual_pct }} > {{ high_pct }} then 'above'
        else 'within'
    end
{%- endmacro %}

{% macro ibu_tinseth(alpha_pct, oz, boil_min, volume_gal, og) -%}
    {#- Mirrors calcs.ibu_tinseth: IBUs from one boil addition -#}
    case when {{ boil_min }} > 0 then
        (1.65 * power(0.000125, {{ og }} - 1.0))
        * ((1 - exp(-0.04 * {{ boil_min }})) / 4.15)
        * ({{ alpha_pct }} / 100.0 * {{ oz }} * 7490 / {{ volume_gal }})
    else 0 end
{%- endmacro %}

{% macro suggestion_tier(is_traditional, brewed_in_style, avg_in_style) -%}
    {#- Mirrors reference.suggestion_tier: 1 proven, 2 traditional, 3 explore, 4 skip -#}
    case
        when {{ brewed_in_style }} and {{ avg_in_style }} >= {{ var('proven_min_score') }} then 1
        when {{ is_traditional }} then 2
        when {{ brewed_in_style }} and {{ avg_in_style }} < {{ var('skip_below_score') }} then 4
        else 3
    end
{%- endmacro %}

{% macro range_status(actual, low, high) -%}
    {#- Mirrors calcs.range_status: below / within / above a published range. A blank high is open-ended
        (e.g. SRM 40+); null when the value or the whole range is unknown. -#}
    case
        when {{ actual }} is null or ({{ low }} is null and {{ high }} is null) then null
        when {{ low }} is not null and {{ actual }} < {{ low }} then 'below'
        when {{ high }} is not null and {{ actual }} > {{ high }} then 'above'
        else 'within'
    end
{%- endmacro %}

{% macro fmt_range(stat, low, high) -%}
    {#- "35-60", "1.050-1.075", "40+": same text as calcs.format_range -#}
    case
        when {{ stat }} in ('OG', 'FG') then
            coalesce(printf('%.3f', {{ low }}), '') ||
            case when {{ high }} is null then '+' else '-' || printf('%.3f', {{ high }}) end
        else
            coalesce(regexp_replace(printf('%.1f', {{ low }}), '\.0$', ''), '') ||
            case when {{ high }} is null then '+' else '-' || regexp_replace(printf('%.1f', {{ high }}), '\.0$', '') end
    end
{%- endmacro %}

{% macro log_type_order(entry_type) -%}
    {#- Mirrors history.LOG_TYPE_ORDER: the order same-day log entries are listed in. -#}
    case {{ entry_type }}
        when 'gravity' then 1 when 'volume' then 2 when 'temperature' then 3 when 'dry_hop' then 4
        when 'addition' then 5 when 'transfer' then 6 when 'package' then 7 when 'tapped' then 8 else 9 end
{%- endmacro %}

{% macro log_entry_text(entry_type, item, amount, unit, gravity, temp_f, notes) -%}
    {#- Mirrors history.LogEntry.text: one readable line per fermentation-log entry. -#}
    trim(concat(
        case {{ entry_type }}
            when 'gravity' then concat('Gravity ', printf('%.3f', {{ gravity }}),
                                       case when {{ item }} is not null then concat(' (', {{ item }}, ')') end)
            when 'volume' then concat('Volume ', printf('%g', {{ amount }}), ' ', coalesce({{ unit }}, 'gal'),
                                      case when {{ item }} is not null then concat(' (', {{ item }}, ')') end)
            when 'temperature' then concat('Temp ', printf('%g', {{ temp_f }}), '°F')
            when 'dry_hop' then concat('Dry hop ', printf('%g', {{ amount }}), ' ', coalesce({{ unit }}, 'oz'), ' ', {{ item }})
            when 'addition' then concat('Added ',
                                        case when {{ amount }} is not null
                                             then concat(printf('%g', {{ amount }}), ' ', coalesce({{ unit }}, ''), ' ') end,
                                        {{ item }})
            when 'transfer' then concat('Transferred', case when {{ item }} is not null then concat(' to ', {{ item }}) end)
            when 'package' then concat('Packaged',
                                       case when {{ amount }} is not null then concat(' ', printf('%g', {{ amount }}), ' ', coalesce({{ unit }}, 'gal')) end,
                                       case when {{ item }} is not null then concat(' (', {{ item }}, ')') end)
            when 'tapped' then concat('On tap', case when {{ item }} is not null then concat(' (', {{ item }}, ')') end)
            else concat(case when {{ temp_f }} is not null then concat(printf('%g', {{ temp_f }}), '°F - ') end,
                        coalesce({{ notes }}, {{ item }}))
        end,
        case when {{ temp_f }} is not null and {{ entry_type }} not in ('temperature', 'note')
             then concat(' at ', printf('%g', {{ temp_f }}), '°F') end,
        case when {{ notes }} is not null and {{ entry_type }} <> 'note' then concat(' - ', {{ notes }}) end
    ))
{%- endmacro %}
