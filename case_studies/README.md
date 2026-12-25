# Case studies

MMF applied after the fact to three public metric failures. None of the three was detected from the structure of the pack alone. The cases show where the tool stops.

MMF checks for slow governance problems:

- Metrics with no clear owner.
- SQL that lives in one person's head.
- Metrics with no tests even though teams rely on them.

The public failures below are mostly logic bugs, framing choices or model problems.

| # | Case | Year | MMF verdict | Lesson |
|---|------|------|-------------|--------|
| 1 | [Netflix "view" redefinition](01_netflix_view_redefinition.md) | 2019-2020 | MISS | A V0 tag records a doubt the analyst already has. It detects nothing |
| 2 | [Facebook video watch time](02_facebook_video_duration.md) | 2014-2016 | MISS | Structural review doesn't catch a logic bug inside the SQL |
| 3 | [Uber MAPC at IPO](03_uber_mapc.md) | 2019 | MISS | A well-defined metric can still be a bad headline metric |

The tool cannot see a definition about to change, logic that is wrong inside a query, or a metric that is the wrong thing to report.

## Why they still matter

They make the framework easier to use honestly. If a team needs SQL review, ownership hygiene and clearer definitions, MMF helps. If it needs protection against misleading aggregation or subtle logic bugs inside a valid query, MMF isn't enough on its own.

## Running them

Each case has a YAML spec and, where needed, a Python script:

```bash
# Netflix: V1 reconstruction vs cautious V0 tagging
python case_studies/01_netflix_run.py

# Any other case: score directly
python -c "
import yaml
from mmf.scoring import score_pack
with open('case_studies/02_facebook_video_duration.yaml') as f:
    pack = yaml.safe_load(f)
print(score_pack(pack))
"
```

## Method notes

- The YAML files are reconstructions from public reporting, not internal specs.
- The framework runs as-is, with no case-specific scoring logic.
- The commentary explains scope. It doesn't rescue the framework after the fact.
