| loaded tool | bg callers | work-unit wall median (ms) | call p99 (ms) | errors | bg rps | other tools' wall median (ms) |
|---|--:|--:|--:|--:|--:|---|
| db_query_simple | 0 | 14.0 | 15.0 | 0.00% | 0.0 | db_query_complex 86.4, slow_api 119.1 |
| db_query_simple | 8 | 42.4 | 48.5 | 0.00% | 706.8 | db_query_complex 111.9, slow_api 156.9 |
| db_query_simple | 16 | 100.6 | 144.0 | 0.00% | 538.6 | db_query_complex 158.1, slow_api 162.4 |
| db_query_simple | 32 | 159.4 | 234.3 | 0.00% | 494.7 | db_query_complex 222.1, slow_api 286.2 |
| db_query_simple | 48 | 177.2 | 235.5 | 0.00% | 488.1 | db_query_complex 372.5, slow_api 325.7 |
| db_query_simple | 64 | 216.6 | 427.3 | 0.00% | 523.9 | db_query_complex 339.9, slow_api 334.5 |
| db_query_complex | 0 | 88.1 | 88.5 | 0.00% | 0.0 | db_query_simple 16.5, slow_api 134.2 |
| db_query_complex | 8 | 135.7 | 143.8 | 0.00% | 128.2 | db_query_simple 45.3, slow_api 142.2 |
| db_query_complex | 16 | 206.6 | 207.2 | 0.00% | 123.6 | db_query_simple 92.4, slow_api 139.8 |
| db_query_complex | 32 | 318.4 | 327.2 | 0.00% | 131.4 | db_query_simple 208.1, slow_api 157.1 |
| db_query_complex | 48 | 462.1 | 1101.5 | 0.00% | 109.9 | db_query_simple 322.3, slow_api 159.7 |
| db_query_complex | 64 | 574.1 | 1024.1 | 0.00% | 95.7 | db_query_simple 547.7, slow_api 150.4 |
| slow_api | 0 | 175.5 | 179.1 | 0.00% | 0.0 | db_query_simple 53.4, db_query_complex 94.2 |
| slow_api | 8 | 124.6 | 157.7 | 0.00% | 91.7 | db_query_simple 15.1, db_query_complex 92.8 |
| slow_api | 16 | 149.1 | 170.6 | 0.00% | 173.6 | db_query_simple 17.6, db_query_complex 92.2 |
| slow_api | 32 | 235.7 | 247.4 | 0.00% | 186.8 | db_query_simple 18.9, db_query_complex 96.0 |
| slow_api | 48 | 311.9 | 321.9 | 0.00% | 184.8 | db_query_simple 22.6, db_query_complex 95.8 |
| slow_api | 64 | 393.7 | 424.8 | 0.00% | 135.1 | db_query_simple 21.1, db_query_complex 96.6 |

```json
{
  "db_query_complex": {
    "uncongested_wall_ms": 88.1,
    "knee_bg_callers": 32,
    "knee_wall_ms": 318.4,
    "saturable": true
  },
  "db_query_simple": {
    "uncongested_wall_ms": 14.0,
    "knee_bg_callers": 8,
    "knee_wall_ms": 42.4,
    "saturable": true
  },
  "slow_api": {
    "uncongested_wall_ms": 124.6,
    "knee_bg_callers": 64,
    "knee_wall_ms": 393.7,
    "saturable": true
  }
}
```
