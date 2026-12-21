# AMLSim 24K-account benchmark extract

This extract uses [IBM AMLSim](https://github.com/IBM-Labs/AMLSim/tree/7338a4bcb1af9bcfea2201ad7daccfe2a4d569ca) at `7338a4bcb1af9bcfea2201ad7daccfe2a4d569ca`. The configuration doubles the account groups in the supplied 10K parameters to 24,086, expands periodic activity, and retains the supplied mix of fan-in, fan-out, and cycle alerts. It fixes seed 42 and simulates 91 days starting on January 1, 2017. The expanded roster includes accounts with no linked transfers.

## Generated files

| File | Contents |
|---|---|
| `accounts.jsonl` | The full roster using `domain/account` v1. Every account is initialized at simulation start. |
| `transactions.jsonl` | Observed linked transfers using `domain/transaction` v1. The extractor converts USD amounts to integer cents. |
| `rejected-rows.jsonl` | Source record ordinals and reasons for transactions outside the account roster or with amounts that cannot be represented as positive integer cents. |
| `truth/alert-membership.jsonl` | Simulator alert ID, pattern, designated main account, SAR flag, and scheduled start/end days for each alert member. |
| `truth/alert-transactions.jsonl` | Simulator alert ID and SAR flag keyed by the extracted transaction ID. |
| `manifest.json` | Simulator revision and seed, inclusive observation start and exclusive end, daily transfer counts, source and artifact hashes, and coverage counts. Source paths are relative to the simulator working directory. |

The raw Java log has no transaction ID column. The extractor uses each row's one-based data record ordinal, tied to that log's SHA-256, as a stable ID within the dataset version. One simulation step is one day. UTC midnight is a day marker, so equally dated events carry no verified within-day order. The truth files stay separate from feature and graph inputs. Planting a pattern gives us simulation truth. Choosing an account target, assigning its availability, and locking chronological cuts are downstream benchmark steps.

## Reproduce on Windows

Use Python 3.11 and the versions below for the legacy AMLSim graph generator. Use a JDK and Maven to build the Java simulator in a separate AMLSim checkout. Install the official [MASON 20 JAR](https://people.cs.gmu.edu/~eclab/projects/mason/) into Maven under `mason:mason:20`, as specified by the pinned AMLSim build. Build and write the dependency classpath from the STRATUM repository root with `$amlsim` set to the absolute path of the pinned checkout, and `JAVA_HOME` set to the JDK path.

```powershell
mvn -q -f (Join-Path $amlsim 'pom.xml') '-Dmaven.test.skip=true' package dependency:build-classpath '-Dmdep.outputFile=target/classpath.txt'
$work = Join-Path $env:LOCALAPPDATA 'STRATUM/benchmarks/amlsim-24k-simulation'
$output = Join-Path $env:LOCALAPPDATA 'STRATUM/benchmarks/amlsim-24k-v1'
New-Item -ItemType Directory -Path (Split-Path -Parent $work) -Force | Out-Null
uv run --no-project --python 3.11 --with 'networkx==1.11' --with 'numpy==1.26.4' python -B packages/ml/tools/amlsim_extract.py prepare $amlsim $work
$classpath = (Join-Path $amlsim 'target/classes') + ';' + (Get-Content (Join-Path $amlsim 'target/classpath.txt') -Raw).Trim()
Push-Location $work
try {
    $env:RANDOM_SEED = '42'
    & (Join-Path $env:JAVA_HOME 'bin/java.exe') '-Xmx2g' -cp $classpath amlsim.AMLSim (Join-Path $work 'config.json')
    if ($LASTEXITCODE -ne 0) { throw 'AMLSim simulation failed' }
} finally {
    Pop-Location
}
python -B packages/ml/tools/amlsim_extract.py extract $work $output
```

The work and output paths must be new directories outside the repository. The extractor reconciles the Java log with the simulator's daily completion counts and publishes the manifest with the finished artifacts. Retain the simulator working directory to check source hashes. Weekly lineage, model fit, and benchmark metrics are outside this extraction step.
