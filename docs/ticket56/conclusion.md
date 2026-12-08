**Candidat retenu pour intégration** — hgb_1 (hist_gradient_boosting).

Validation : accuracy=0.89174, F1 phishing=0.85880, macro-F1=0.88551, rappel=0.82946, FPR=0.06728.

Le test final n'a pas été utilisé. Le YAML ci-dessous est une proposition à relire, pas une promotion en production.

```yaml
model:
  name: hist_gradient_boosting
  params:
    max_iter: 100
    learning_rate: 0.1
    max_leaf_nodes: 31
    early_stopping: false
    random_state: 42
inference:
  phishing_threshold: 0.5
```