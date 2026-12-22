"""Injury surveillance analytics (synthetic demo).

Epidemiology-style calculations for observational injury data:
crude and age-standardized incidence rates, rate ratios with 95% CIs,
odds ratios, linear trend, and pre/post intervention comparison.
All inputs are caller-supplied counts; no real health data.
"""
import math

def crude_rate(cases, population, per=10000):
    if population <= 0: raise ValueError("population must be positive")
    if cases < 0: raise ValueError("cases must be >= 0")
    return cases / population * per

def age_standardized_rate(strata, per=10000):
    """strata: list of (cases, population, standard_weight). Weights sum to 1."""
    total_w = sum(w for _,_,w in strata)
    if abs(total_w - 1.0) > 1e-6: raise ValueError("weights must sum to 1")
    return sum(crude_rate(c,p,per)*w for c,p,w in strata)

def rate_ratio(cases1, pop1, cases2, pop2):
    """Rate ratio group1/group2 with log-method 95% CI."""
    if min(cases1,cases2) <= 0: raise ValueError("cases must be positive for CI")
    rr = (cases1/pop1)/(cases2/pop2)
    se = math.sqrt(1/cases1 + 1/cases2)
    lo, hi = math.exp(math.log(rr)-1.96*se), math.exp(math.log(rr)+1.96*se)
    return {"rate_ratio": rr, "ci95": (lo,hi), "significant": lo>1 or hi<1}

def odds_ratio(a,b,c,d):
    """2x2 table a/b exposed cases/non, c/d unexposed. Woolf CI."""
    if min(a,b,c,d) <= 0: raise ValueError("cells must be positive")
    orr = (a*d)/(b*c)
    se = math.sqrt(1/a+1/b+1/c+1/d)
    lo, hi = math.exp(math.log(orr)-1.96*se), math.exp(math.log(orr)+1.96*se)
    return {"odds_ratio": orr, "ci95": (lo,hi), "significant": lo>1 or hi<1}

def linear_trend(years, rates):
    n=len(years)
    if n<2 or n!=len(rates): raise ValueError("need matching series >=2")
    mx, my = sum(years)/n, sum(rates)/n
    slope = sum((x-mx)*(y-my) for x,y in zip(years,rates))/sum((x-mx)**2 for x in years)
    return {"slope_per_year": slope, "intercept": my-slope*mx,
            "pct_change_first_last": (rates[-1]-rates[0])/rates[0]*100 if rates[0] else None}

def intervention_effect(pre_cases, pre_pop, post_cases, post_pop):
    r = rate_ratio(post_cases, post_pop, pre_cases, pre_pop)
    pre, post = crude_rate(pre_cases,pre_pop), crude_rate(post_cases,post_pop)
    return {"pre_rate": pre, "post_rate": post, "abs_change": post-pre,
            "pct_change": (post-pre)/pre*100 if pre else None, **r}

def surveillance_table(rows, per=10000):
    """rows: dicts group/cases/population -> report-ready rows sorted by rate desc."""
    out=[{**r, "rate": round(crude_rate(r["cases"],r["population"],per),2)} for r in rows]
    return sorted(out, key=lambda r:-r["rate"])
