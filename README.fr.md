# Film Lab · 映修

[English](README.md) · **Français** · [繁體中文](README.zh-TW.md) · [Dernière version](https://github.com/tuolaji996/film-lab/releases/latest)

Restaurez vos anciens films dans un navigateur, sur votre propre machine Linux. Envoyez une vidéo, vérifiez cinq secondes du résultat, puis réutilisez la même source pour traiter le film entier. Par défaut, une vidéo de 640×360 passe à 1920×1080. Un film en 4:3 conserve ses proportions à 1440×1080.

![Film Lab après la restauration de cinq secondes de vidéo sur GPU, avec aperçu et téléchargement du résultat en 1080p](docs/images/demo-fr.png)

*Cet extrait de cinq secondes est passé de 360p à 1080p avec FSRCNNX sur une Radeon RX 6900 XT.*

## Image GPU pour Linux amd64

```bash
docker pull ghcr.io/tuolaji996/film-lab:gpu
```

Consultez le [guide Docker](docs/docker.md#prebuilt-gpu-image) pour lancer le conteneur sur AMD, Intel, NVIDIA ou Hyper-V GPU-PV. Le pilote doit être installé sur l’hôte. La [restauration des visages](docs/docker.md#optional-portrait-enhancement) est une option à installer séparément, réservée à un usage non commercial.

## Démarrage rapide

Sur Linux x86-64, installez Git et Python 3. En mode natif, le lanceur utilise `uv` ou l’installe avec `venv` et pip. Il utilise le Nginx du système ou tente d’en extraire une copie locale avec APT. La première installation nécessite Internet. Le traitement des vidéos reste local.

```bash
git clone https://github.com/tuolaji996/film-lab.git
cd film-lab
./deploy.sh
```

Ouvrez l’adresse affichée dans le terminal. **Par défaut, l’accès est local et le port est choisi aléatoirement.** Laissez le terminal ouvert pendant le traitement. Utilisez Ctrl+C pour arrêter le service. La configuration de base utilise FFmpeg pour réduire le bruit, accentuer les détails et agrandir l’image, sans télécharger de modèle.

Pour travailler en arrière-plan avec Docker Engine et Compose v2, lancez plutôt `./deploy.sh --docker` avec un compte ordinaire autorisé à utiliser Docker. Pour arrêter le service, exécutez `docker compose down` dans le même répertoire. Consultez le [guide Docker](docs/docker.md).

## Restaurer un film

1. Choisissez un fichier MP4, MOV, MKV ou AVI. Gardez **Automatique**, **1080p** et **Essai 5 s**, puis cliquez sur **Lancer la restauration**.
2. Consultez l’aperçu dans la file d’attente. Pour un gros plan, essayez **Améliorer les visages** si le modèle est installé. Comparez les yeux et la bouche en mouvement. Les détails générés peuvent modifier les traits.
3. Sélectionnez **Réutiliser la source**, puis **Vidéo entière** et relancez le traitement. Téléchargez le MP4. **Supprimer** arrête la tâche et efface ses fichiers sur le serveur, y compris la vidéo exportée. L’original sur votre appareil et les copies téléchargées restent intacts.

Les **Réglages avancés** permettent de choisir un moteur installé, une sortie 720p ou 4×, un essai de 60 secondes, un instant de départ et un sous-dossier de destination. Le mode automatique privilégie FSRCNNX, puis SRMD, puis FFmpeg. Sélectionnez RealBasicVSR manuellement pour exploiter les images voisines.

## Réseau local et stockage

```bash
./deploy.sh --lan --port 8765 --data "$HOME/film-state" --output "$HOME/Videos/Restored"
```

- `--lan` choisit l’interface réseau par défaut. Si plusieurs interfaces sont disponibles, précisez une adresse IPv4 privée de la machine avec `--lan 192.168.1.50`. Sur l’autre appareil, ouvrez l’adresse avec le port affiché. Omettez `--port` pour un port aléatoire ou choisissez une valeur de 1024 à 65535.
- L’accès réseau nécessite OpenSSL. Au premier lancement, le mot de passe généré pour le compte `film` est enregistré dans `login.txt` sous `--data`. **Utilisez uniquement un réseau local de confiance.** L’authentification HTTP Basic de Nginx laisse les échanges en clair. Tous les utilisateurs ont accès à la même file et peuvent télécharger ou supprimer les vidéos. Évitez toute exposition à Internet.
- `--data` contient les sources envoyées, les identifiants et les points de reprise. `--output` reçoit les MP4. Les valeurs par défaut sont `./film-data` et `./exports`. Choisissez deux dossiers accessibles en écriture, distincts, non imbriqués et hors de `web/`. Conservez les mêmes chemins pour retrouver les exports des tâches précédentes.
- Un point de reprise correspond à environ une minute de vidéo terminée. Prévoyez la place pour la source, les segments temporaires, le MP4 final et une réserve de 2 Gio. Une résolution supérieure peut donner un fichier plus volumineux que l’original.

## GPU et virtualisation

| Environnement | Traitement et vérification |
| --- | --- |
| Linux x86-64 en mode natif | Traitement sur processeur testé sous Ubuntu 26.04. Le décodage et la mise à l’échelle par VA-API sont possibles pour certaines sources H.264. |
| Hôte Windows 11, Hyper-V, invité Ubuntu 26.04, AMD Radeon RX 6900 XT 16 Go | Testé avec GPU-PV. FSRCNNX utilise OpenGL via D3D12. SRMD utilise NCNN et le calcul Vulkan expérimental de Mesa Dozen. |
| Autres GPU compatibles OpenGL 4.3 | FSRCNNX détecte l’accélération matérielle via EGL ou GLX. Les autres modèles, WSL et le passage direct PCI restent à vérifier. Le moteur SRMD cible la RX 6900 XT. |
| Docker Compose | Processeur par défaut. Les configurations GPU sont disponibles, mais leur fonctionnement de bout en bout sur Docker Engine reste à vérifier. |

Sous Hyper-V, installez d’abord le [pilote AMD GPU-PV associé](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv). Vérifiez les [prérequis de compilation](gpu/README.md) avant d’utiliser `--vulkan`. Cette configuration s’appuie sur D3D12 et fonctionne sans ROCm.

| Option | Composants installés |
| --- | --- |
| `--gl` | [FSRCNNX](glai/README.md) avec accélération matérielle OpenGL. Sous Docker, active uniquement OpenGL, y compris sous Hyper-V. |
| `--vulkan` | En mode natif, compile Dozen et [SRMD](ncnn/README.md) et inclut `--gl`. Sous Docker, équivaut à `--gpu hyperv`. |
| `--vsr` | [RealBasicVSR](vsr_vendor/README.md) avec PyTorch sur processeur. Le traitement des images voisines peut prendre plusieurs secondes par image. |
| `--faces` | YuNet et CodeFormer sur processeur. **Usage non commercial uniquement.** Consultez les [sources et licences des modèles](docs/models.md). |

Combinez les options selon vos besoins, par exemple `./deploy.sh --gl --faces` pour un usage personnel. Les réseaux de neurones ciblent les vidéos de basse résolution et peuvent réduire la taille des images avant traitement. Conservez l’original pour vos archives.

### GPU sous Docker et traitement des visages

Lancez `./deploy.sh --docker --gpu` pour la détection automatique, ou précisez `--gpu hyperv`, `--gpu nvidia` ou `--gpu dri`. La détection vérifie successivement Hyper-V, NVIDIA et DRI pour AMD ou Intel. Installez les pilotes sur l’hôte. Hyper-V exige OpenGL et Vulkan, sauf avec `./deploy.sh --docker --gl`. Si le test d’un modèle requis échoue, le démarrage est interrompu. Les GPU NVIDIA exigent NVIDIA Container Toolkit. Pour AMD ou Intel, sélectionnez le périphérique avec `FILM_RENDER_NODE`. Voir le [guide Docker](docs/docker.md).

Pour un usage personnel, `./deploy.sh --docker --faces --face-threads 6` autorise jusqu’à six fils d’exécution sur le processeur pour CodeFormer uniquement. La valeur par défaut `0` active le réglage automatique. L’affinité processeur et les quotas cgroup s’appliquent en mode natif et sous Docker.

## Compression automatique

Chaque moteur produit un MP4 en H.264 (libx264, CRF 21, préréglage fast, yuv420p) à fréquence d’images constante. La première piste audio, si elle existe, est encodée en AAC stéréo à 128 kbit/s. Les autres pistes audio, les sous-titres et les chapitres sont omis.

## Architecture de Film Lab

```mermaid
flowchart TD
    UI["Navigateur · web/"] --> N["Nginx · gateway.py"]
    N --> Q["Envoi et file de traitement · server.py"]
    Q --> W["render.py"]
    W --> G["Mise à l’échelle sur GPU · FSRCNNX / SRMD"]
    W --> C["Restauration sur CPU · FFmpeg / RealBasicVSR"]
    G --> F["Visages en option · CodeFormer"]
    C --> F
    F --> E["FFmpeg · H.264 MP4"]
    E --> D["Aperçu et téléchargement · /exports"]
```

L’[interface web](web/) transmet les tâches à [FastAPI](server.py) via [Nginx](gateway.py). Le [moteur de traitement](render.py) exécute une tâche à la fois. Dans Docker, le [gestionnaire de stockage](storage.py) conserve les sources et les points de reprise dans `/data` et les vidéos terminées dans `/exports`.
