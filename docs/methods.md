# Analysis methods

## Sample and exposure

The analysis includes 272 matches, 544 team-match observations, and 3,253
eligible player-match observations across three FIFA competitions. Eligible
players are starting outfield players who completed at least 90 minutes.
Goalkeepers, substitutes, and starters playing fewer than 90 minutes are excluded.

FIFA roster and substitution data determine player exposure. Nominal match
duration is 90 minutes, or 120 minutes for adult matches requiring extra time.
Cumulative player metrics are divided by actual player exposure and multiplied
by 90, then averaged across eligible players within each team-match. Missing
values are excluded from each mean; an entirely missing measure stays missing.
Maximum speed and tackle-success proportions are averaged without time scaling.
Team event counts are expressed per 90 nominal match-minutes. Team duration
measures are not time-normalized.

Defensive high-, mid-, and low-block areas are rectangular proxies calculated
as reported width multiplied by longitudinal block dimension. These are not
convex-hull areas. Locomotor metrics describe the whole match, including periods
in possession.

## Indicator selection

The primary analysis starts with 23 candidates. For any pair with absolute
Pearson correlation above .90, the variable with the higher average absolute
correlation with the other active candidates is removed. The retained variables
are standardized for PCA. Components with eigenvalues greater than 1 are retained
and rotated with varimax. A variable enters PLS when its largest absolute rotated
loading is at least .65 and is assigned to that component.

The primary results retain 14 indicators across six components and explain
67.66% of the candidate variance after redundancy screening.

## Index estimation and uncertainty

The index uses a Mixed Two-Step higher-order PLS model with formative Mode B
composites and centroid inner weighting. The net total-distance coefficient
determines score orientation. Scores are transformed to a 0–10 scale using the
development-sample range. Higher scores express the oriented multivariate
profile and do not imply better defensive outcomes by construction.

The random seed is 20260718. The analysis obtains 5,000 successful bootstrap
resamples by sampling matches with replacement within tournament and retaining
paired team observations. Indicator selection and component assignments are
fixed during resampling; both PLS stages are re-estimated and sign-aligned.
Tolerance is 1e-6 and the maximum iteration count is 1,000. Failed fits are
replaced, with a maximum permitted failure rate of 5%. Inference uses percentile
95% intervals and empirical two-sided p-values, with Benjamini–Hochberg adjustment
across estimated PLS parameters.

## Mixed-effects models

Models use REML estimation, crossed random intercepts for tournament-specific
team and match, and Satterthwaite degrees of freedom:

```r
dpi_pls_10 ~ level + (1 | team_unit) + (1 | tournament_match_id)
outcome ~ level + dpi_pls_z + (1 | team_unit) + (1 | tournament_match_id)
```

Forced turnovers and ball-recovery time are external validation outcomes and
do not enter index construction. The two DPI criterion coefficients form one
false-discovery-rate family. Pairwise tournament contrasts form a separate
family of three tests; candidate-to-DPI diagnostics form a family of 23 tests.
The tournament omnibus test is a Type I F test without multiplicity adjustment.
Singularity and convergence diagnostics are exported with each model.

In the primary results, tournament differences are not significant (p = .914).
A one-SD higher DPI is associated with 2.34 additional forced turnovers per
90 minutes (95% CI 1.60–3.07; adjusted p < .001). Ball-recovery time is not
associated with DPI (adjusted p = .623); its match random-intercept variance
is zero and the model is singular.
