# session-audit

Un plugin Claude Code qui fait relever à chaque dev **où son travail avec Claude Code coince**, et **ce qui dans son setup ou ses prompts peut y contribuer**. Les rapports anonymisés sont centralisés dans une collecte privée pour les comparer entre devs.

## Pourquoi

On a beaucoup d'impressions sur ce qui marche ou pas avec les agents de code, et peu de données. Un audit manuel des sessions de trois devs a montré des frictions communes : vérifier ce qui a vraiment été livré, débloquer des accès à la main, reprendre le fil des sessions longues. Il a aussi montré que chaque setup est différent (skills, MCP, plugins, hooks, modèle, effort). Ce plugin rend cet audit reproductible, pour que chacun puisse le lancer et qu'on puisse agréger les résultats.

Il ne propose ni solution ni produit. Il observe.

## Ce que fait `/session-audit`

1. **Inventaire** du setup et de l'usage réel sur 30 jours : version de Claude Code, modèle, effort, mode de permission, hooks (leur type seulement), plugins, skills, serveurs MCP et connecteurs, et ce qui a réellement servi. Le script `inventory.py` ne sort que des noms et des comptes, jamais de valeurs, d'URLs, de commandes ni de secrets.
2. **Lecture** d'un échantillon de 20 sessions maximum, avec volontairement quelques sessions qui se sont bien passées, comme contre-exemples.
3. **Frictions** : pour chacune, ce que le dev cherchait à faire, ce qui s'est passé, ce qu'il a dû faire lui-même et le résultat. Elles sont regroupées en 5 problèmes maximum, dans des catégories communes à tous les rapports.
4. **Anti-patterns** du setup et des prompts (voir plus bas). Le script propose des candidats, Claude confirme chacun en le lisant.
5. **Tâches récurrentes** confiées à l'agent, comme candidates à des évaluations sur le travail réel.
6. **Rapport** dans `~/claude-session-audit-<date>.md`, terminé par un bloc JSON au schéma fixe.
7. **Envoi** à la collecte, seulement après relecture et un « oui » explicite du dev. Sinon, le rapport reste en local.

## Confidentialité

- L'audit est en **lecture seule** : il n'utilise ni le web ni aucun connecteur. Le seul envoi réseau est l'étape 7.
- Les noms de collègues, clients, partenaires et dépôts internes sont **anonymisés**. Les secrets sont ignorés, jamais recopiés.
- Le dev relit le rapport entier avant l'envoi et peut le modifier ou le garder pour lui.
- **Les devs ne voient pas les rapports des autres.** Le token d'envoi permet seulement d'écrire. Seul le détenteur du token admin peut lire.
- Aucun token n'est dans ce dépôt. Le token d'envoi se demande au responsable de la collecte.

## Installation (pour un dev)

```
/plugin marketplace add misnard/session-audit
/plugin install session-audit@session-audit
```

Pour pouvoir envoyer ton rapport, demande le token d'envoi à @misnard, copie-le, puis :

```bash
mkdir -p ~/.config/session-audit && pbpaste > ~/.config/session-audit/token && chmod 600 ~/.config/session-audit/token
```
(ou exporte `SESSION_AUDIT_TOKEN`). Sans token, l'audit fonctionne quand même et le rapport reste en local.

Puis, dans une nouvelle session : `/session-audit` (ou « audite mes sessions »). Compte un moment : Claude lit plusieurs sessions avant d'écrire.

## Anti-patterns relevés

| Pattern | En bref | Source |
|---|---|---|
| `verification-ritual` | « double-check » en consigne générale | Unhobbling |
| `redundant-review` | relecture à chaque étape au lieu d'un contrôle final | Unhobbling |
| `reasoning-scaffold` | « think step by step », `<thinking>`, « ultrathink » | Unhobbling |
| `fixed-process` | étapes ou règles imposées sans raison, ou périmées | Unhobbling |
| `narrow-tools` | outils mono-usage qui se recoupent ou plafonnent ce que Claude peut faire, MCP jamais utilisés | Unhobbling |
| `mandatory-delegation` | délégation imposée, rôles de sous-agents fixes | Unhobbling |
| `undersized-budget` | budget de tokens ou de mots trop petit | Unhobbling |
| `no-sense-of-time` | limite de temps sans horloge visible | Unhobbling |
| `booster` | IMPORTANT, MUST, CRITICAL à la place du réglage d'effort | Unhobbling |
| `additive-context` | contexte de pilotage qui ne fait que grossir, périmé ou contradictoire | From Vibes to Data |
| `missing-context` | le dev réexplique la même convention d'une session à l'autre | From Vibes to Data |
| `unmeasured-change` | outil ou contexte ajouté (économie de tokens, routage de modèle, hook) sans mesure | From Vibes to Data |

Ce sont des observations, pas des verdicts : un pattern n'est relié à une friction que si une session montre les deux ensemble. Pour corriger CLAUDE.md et les skills, `/doctor prompt-audit` existe dans Claude Code (selon l'article Unhobbling ; demande peut-être une version récente).

Références :
- « Unhobbling agent harnesses », claude.dev, décembre 2026
- « From Vibes to Data: Evaluating Agents on Your Real Work », talk (YouTube)

## Collecte

Un Worker Cloudflare avec une base D1 (`worker/`) :

| Route | Token | Effet |
|---|---|---|
| `POST /submit` | `SUBMIT_TOKEN` (donné en privé aux devs) | enregistre un rapport, renvoie son `id` comme reçu |
| `GET /export` | `ADMIN_TOKEN` (responsable seulement) | renvoie tous les rapports, avec le bloc JSON déjà parsé |

Déployé sur `https://session-audit.maher-isnard.workers.dev`.

### Agréger (responsable)

```bash
. ~/.session-audit-tokens
curl -fsS "$SESSION_AUDIT_URL/export" -H "Authorization: Bearer $ADMIN_TOKEN" > audits.json
```
Donne `audits.json` à Claude pour une synthèse entre devs : problèmes communs, anti-patterns qui reviennent, tâches récurrentes partagées.

### Redéployer ou changer les tokens

```bash
cd worker
npx wrangler deploy
openssl rand -hex 24 | npx wrangler secret put SUBMIT_TOKEN   # puis le redonner aux devs
openssl rand -hex 32 | npx wrangler secret put ADMIN_TOKEN
```
`wrangler secret put` ne réaffiche pas les tokens : note-les au moment où tu les génères.

Changer `SUBMIT_TOKEN` oblige à le redonner à chaque dev. Fais-le si de faux rapports arrivent ou si le token a fuité.

## Structure

```
.claude-plugin/          manifeste du plugin et de la marketplace
skills/session-audit/
  SKILL.md               la procédure suivie par Claude
  inventory.py           inventaire et candidats anti-patterns (lecture seule, Python standard)
worker/                  collecte : Worker Cloudflare + D1
```

## Limites connues

- Les candidats anti-patterns viennent de regex : beaucoup de faux positifs, que Claude écarte en lisant.
- Un dev ne peut pas supprimer un rapport déjà envoyé : demande au responsable.
- Le token d'envoi est partagé entre les devs : un dev peut envoyer un faux rapport (pas en lire).
