# Local Video Clipper — outil gratuit de clipping vidéo hors ligne

[English documentation](README.md) · [Code source sur GitHub](https://github.com/Altura-ma/local-video-clipper)

Local Video Clipper transforme des **vidéos locales longues en extraits verticaux 9:16** prêts à être relus puis exportés vers TikTok, YouTube Shorts et Instagram Reels. C'est un outil CLI open source conçu pour les monteurs, créateurs faceless, monteurs de podcasts et agents IA qui disposent déjà des timestamps de leurs meilleurs passages.

## Pourquoi un clipper local ?

- Pas d'abonnement, de crédits de génération, de clé API ni d'envoi de vidéo à un service distant.
- Découpe par début et durée, recadrage centré ou adaptation du cadre (bandes noires), MP4 H.264/AAC en 720×1280 ou 1080×1920.
- Lots reproductibles via un manifeste JSON et mode `--dry-run` avant tout encodage.
- Les fichiers sources sont préservés ; pas d'écrasement des sorties par défaut.

## Prérequis

Python 3.10+ et une installation FFmpeg fonctionnelle avec encodeurs H.264 (libx264) et AAC. Installe FFmpeg depuis une source de confiance ; le programme ne télécharge rien lui-même. Vérifie `ffmpeg -version`.

## Exemple : transformer une vidéo en Short

```bash
git clone https://github.com/Altura-ma/local-video-clipper.git
cd local-video-clipper
mkdir -p out
python3 clipper.py clip video.mp4 out/clip.mp4 --start 00:01:24 --duration 18 --mode crop
```

Utilise `--mode fit` si le cadrage d'origine est important (texte à l'écran, capture logicielle, plusieurs personnes). Ajoute `--size 720` pour une sortie plus petite. Vérifie les commandes avant encodage avec `--dry-run`.

## Exemple : clipping en lot

Écris un fichier `clips.json` à côté de la source :

```json
{"clips":[
  {"input":"video.mp4","output":"out/clip-01.mp4","start":24,"duration":15,"mode":"crop"},
  {"input":"video.mp4","output":"out/clip-02.mp4","start":62,"duration":20,"mode":"fit"}
]}
```

```bash
mkdir -p out
python3 clipper.py batch clips.json --dry-run
python3 clipper.py batch clips.json
```

Les chemins du manifeste sont relatifs à son dossier. Les dossiers de sortie doivent exister.

## Pour les campagnes de Content Rewards

Utilise exclusivement les rushes que tu es autorisé à remonter. Vérifie le contrat de chaque campagne : durée minimale, sources et musiques autorisées, langue, mentions commerciales et délais. Identifie les passages intéressants, prépare un manifeste, exporte, vérifie les extraits (image, son, contexte, droits) puis publie manuellement si tu le souhaites.

Le clipper ne sélectionne pas automatiquement les meilleurs passages, ne génère ni vidéo ni voix avec de l'IA et **ne publie pas sur les réseaux sociaux**. Il ne garantit pas de vues ni de rémunération. Il se concentre volontairement sur un montage local, prévisible et reproductible.

## Licence

MIT pour le code original. FFmpeg est un logiciel distinct soumis à sa propre licence. Les vidéos traitées restent soumises aux droits de leurs auteurs.
