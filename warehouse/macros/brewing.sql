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
