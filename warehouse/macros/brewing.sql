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
