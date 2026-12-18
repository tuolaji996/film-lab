'use strict';

// Column order is shared across controls, live status messages and worker errors.
const languages = ['zh-Hant', 'en', 'fr'];
const dictionary = {
  language: ['語言', 'Language', 'Langue'],
  connecting: ['連線中', 'Connecting', 'Connexion…'],
  online: ['已連線', 'Connected', 'Connecté'],
  offline: ['連線中斷', 'Disconnected', 'Déconnecté'],
  free: ['{0} GB 可用', '{0} GB free', '{0} Go libres'],
  title: ['影片修復', 'Video restoration', 'Restauration vidéo'],
  source: ['影片來源', 'Source video', 'Vidéo source'],
  drop: ['拖放影片到這裡', 'Drop a video here', 'Déposez une vidéo ici'],
  choose: ['選擇影片', 'Choose video', 'Choisir une vidéo'],
  replace: ['更換影片', 'Change video', 'Changer de vidéo'],
  selected: ['{0} MB · 保留原始比例', '{0} MB · Original aspect ratio', '{0} Mo · Proportions conservées'],
  reuseSource: ['沿用已上傳的原片 · 保留原始比例', 'Reusing original · Original aspect ratio', 'Vidéo déjà envoyée · Proportions conservées'],
  settings: ['修復設定', 'Settings', 'Réglages'],
  mode: ['修復模式', 'Mode', 'Mode'],
  gl: ['GPU · FSRCNNX', 'GPU · FSRCNNX', 'GPU · FSRCNNX'],
  vk: ['Vulkan · SRMD', 'Vulkan · SRMD', 'Vulkan · SRMD'],
  vsr: ['RealBasicVSR · 多幀', 'RealBasicVSR · CPU', 'RealBasicVSR · CPU'],
  fast: ['快速修復 · 降噪銳化', 'Fast · Denoise', 'Rapide · Débruitage'],
  fastName: ['快速修復', 'Fast', 'Rapide'],
  auto: ['自動修復', 'Auto restore', 'Automatique'],
  advanced: ['進階設定', 'Advanced settings', 'Réglages avancés'],
  length: ['試修長度', 'Test clip', 'Extrait'],
  longTrial: ['試修 60 秒', 'Test 60 s', 'Essai 60 s'],
  previewTip: ['試修滿意後再修復全片。', 'Check the preview before restoring the entire video.', 'Vérifiez l’aperçu avant de restaurer la vidéo entière.'],
  face: ['人像增強', 'Enhance faces', 'Améliorer les visages'],
  unavailable: ['未安裝', 'Not installed', 'Non installé'],
  range: ['修復範圍', 'Length', 'Durée'],
  trial: ['試修 5 秒', 'Test 5 s', 'Essai 5 s'],
  minute: ['60 秒', '60 s', '60 s'],
  whole: ['全片', 'Full video', 'Vidéo entière'],
  start: ['開始秒數', 'Start (s)', 'Début (s)'],
  size: ['輸出尺寸', 'Output', 'Format'],
  folder: ['子資料夾', 'Subfolder', 'Dossier'],
  saveIn: ['伺服器儲存位置', 'Server destination', 'Sur le serveur'],
  optional: ['選填，例如「經典電影」', 'Optional, e.g. Classics', 'Facultatif, ex. Classiques'],
  defaultFolder: ['預設資料夾', 'Default folder', 'Dossier par défaut'],
  invalidFolder: ['資料夾名稱限 64 字，可用文字、數字、空格、短橫線及底線。', 'Use up to 64 letters, digits, spaces, hyphens or underscores for the subfolder.', 'Utilisez au plus 64 lettres, chiffres, espaces, tirets ou traits de soulignement.'],
  submit: ['開始修復', 'Start restoration', 'Lancer la restauration'],
  abort: ['取消上傳', 'Cancel upload', 'Annuler l’envoi'],
  prepare: ['準備上傳…', 'Preparing upload…', 'Préparation de l’envoi…'],
  creating: ['建立任務中…', 'Creating job…', 'Création de la tâche…'],
  uploading: ['上傳中 {0}%', 'Uploading {0}%', 'Envoi à {0} %'],
  queue: ['修復佇列', 'Restoration queue', 'File d’attente'],
  empty: ['尚無修復任務', 'No jobs yet', 'Aucune tâche'],
  progress: ['修復進度', 'Restoration progress', 'Progression de la restauration'],
  close: ['關閉', 'Close', 'Fermer'],
  deleteJob: ['刪除任務', 'Delete job', 'Supprimer la tâche'],
  cancel: ['取消', 'Cancel', 'Annuler'],
  confirm: ['確認刪除', 'Confirm deletion', 'Confirmer la suppression'],
  deletePrompt: ['要停止「{0}」並刪除伺服器上的任務檔案和成品嗎？原始檔案和已下載的影片都會保留。', 'Stop “{0}” and delete its files and output on the server? Your original and downloads will be kept.', 'Arrêter « {0} » et supprimer ses fichiers et sa vidéo sur le serveur ? L’original et les téléchargements seront conservés.'],
  preview: ['預覽', 'Preview', 'Aperçu'],
  download: ['下載', 'Download', 'Télécharger'],
  reuse: ['重新使用', 'Reuse source', 'Réutiliser la source'],
  remove: ['刪除', 'Delete', 'Supprimer'],
  span: ['從 {0} 秒起取 {1} 秒', '{1} s starting at {0} s', '{1} s à partir de {0} s'],
  queued: ['排隊中', 'Queued', 'En attente'],
  running: ['修復中', 'Restoring', 'Restauration en cours'],
  done: ['已完成', 'Completed', 'Terminé'],
  error: ['修復失敗', 'Restoration failed', 'Échec de la restauration'],
  eta: ['約剩 {0}', 'About {0} left', 'Environ {0} restantes'],
  hours: ['{0} 小時', '{0} h', '{0} h'],
  minutes: ['{0} 分', '{0} min', '{0} min'],
  seconds: ['{0} 秒', '{0} s', '{0} s'],
  elapsed: ['耗時 {0}', 'Elapsed {0}', 'Temps écoulé {0}'],
  enhancements: ['人臉增強 {0} 次', 'Face enhancements · {0}', 'Retouches de visages · {0}'],
  noFaces: ['未偵測到人臉', 'No faces detected', 'Aucun visage détecté'],
  faceFirstUse: ['首次修復時會自動下載約 360 MiB 的模型，之後可離線使用。', 'The first job downloads about 360 MiB of models for offline reuse.', 'Le premier traitement télécharge environ 360 Mio de modèles réutilisables hors ligne.'],
  face_download: ['正在下載人像模型', 'Downloading face models', 'Téléchargement des modèles de visages'],
  face_download_failed: ['人像模型下載失敗，請檢查伺服器網路後重新使用原片。', 'Model download failed. Check the server connection and reuse the source.', 'Échec du téléchargement. Vérifiez la connexion du serveur et réutilisez la source.'],
  face_integrity: ['人像模型驗證失敗，已停止修復。請重試。', 'Model verification failed. Please retry.', 'Échec de la vérification du modèle. Réessayez.'],
  face_space: ['人像模型空間不足，請保留至少 2.4 GiB 後重試。', 'Free at least 2.4 GiB for face models and retry.', 'Libérez au moins 2,4 Gio pour les modèles et réessayez.'],
  faceTip: ['人像增強較慢，可能改變五官，限非商用。', 'Slower processing. May change facial features. Noncommercial use only.', 'Traitement plus lent pouvant modifier les traits du visage. Usage non commercial uniquement.'],
  vsrTip: ['多幀推論使用 CPU，每幀可能需數秒，建議先試修。', 'Multi-frame restoration on CPU may take several seconds per frame. Try a short clip first.', 'La restauration multi-image sur CPU peut prendre plusieurs secondes par image. Faites un essai court.'],
  vkTip: ['Vulkan 使用實驗性驅動，建議先試修 5 秒。', 'Vulkan support is experimental. Try a 5-second clip first.', 'La prise en charge de Vulkan est expérimentale. Testez d’abord un extrait de 5 secondes.'],
  pickOne: ['請一次選擇一部影片。', 'Choose one video at a time.', 'Choisissez une seule vidéo à la fois.'],
  failed: ['處理失敗，請確認影片格式及磁碟空間。', 'Check the video format and available disk space.', 'Vérifiez le format de la vidéo et l’espace disque disponible.'],
  uploadFailed: ['上傳中斷，請檢查服務連線。', 'Upload interrupted. Check the server connection.', 'Envoi interrompu. Vérifiez la connexion au serveur.'],
  deleteFailed: ['無法確認刪除結果，請檢查服務連線。', 'Could not confirm deletion. Check the server connection.', 'Suppression non confirmée. Vérifiez la connexion au serveur.'],
  frames: ['多幀修復中 · 第 {0}–{1} 幀', 'Restoring frames {0}–{1}', 'Restauration des images {0}–{1}'],
  faceFrame: ['人像增強 · 第 {0} 幀', 'Enhancing faces · Frame {0}', 'Retouche des visages · Image {0}']
};

// Existing jobs store original worker messages, including jobs created before translation.
const messages = [
  ['等候修復', 'Queued', 'En attente'],
  ['等待繼續修復', 'Waiting to resume', 'En attente de reprise'],
  ['檢查影片', 'Checking video', 'Vérification de la vidéo'],
  ['準備模型及影片', 'Preparing model and video', 'Préparation du modèle et de la vidéo'],
  ['VA-API 縮放與降噪銳化', 'VA-API · Scaling and filtering', 'VA-API · Mise à l’échelle et filtrage'],
  ['CPU 降噪銳化', 'CPU · Denoising and sharpening', 'CPU · Réduction du bruit et amélioration de la netteté'],
  ['合併畫面及音訊', 'Combining video and audio', 'Assemblage de la vidéo et du son'],
  ['修復完成', 'Completed', 'Terminé'],
  ['工作程序中斷，請檢查記憶體和可用空間後重試', 'Job interrupted. Check memory and disk space before retrying.', 'Tâche interrompue. Vérifiez la mémoire et l’espace disque avant de réessayer.'],
  ['空間不足，請釋放磁碟空間並重新修復', 'Free up disk space and retry.', 'Libérez de l’espace disque et réessayez.'],
  ['不支援此影片尺寸', 'Unsupported video dimensions.', 'Dimensions vidéo non prises en charge.'],
  ['開始秒數超出片長', 'Start time exceeds video length.', 'Le début dépasse la durée de la vidéo.'],
  ['輸出尺寸超出範圍，請改選 720p 或 1080p', 'Output too large. Choose 720p or 1080p.', 'Format de sortie trop grand. Choisissez 720p ou 1080p.'],
  ['影片長寬比超出範圍', 'Unsupported aspect ratio.', 'Proportions non prises en charge.'],
  ['影片解碼或編碼失敗，請檢查檔案或可用空間', 'Video codec error. Check the file and free disk space.', 'Erreur de codec vidéo. Vérifiez le fichier et l’espace disque.'],
  ['讀取畫格失敗', 'Could not read a frame.', 'Impossible de lire une image.'],
  ['Vulkan 推論失敗，請改用 FSRCNNX', 'Vulkan failed. Try FSRCNNX.', 'Échec de Vulkan. Essayez FSRCNNX.'],
  ['找不到可修復的畫格，請檢查開始時間或檔案', 'No frames found. Check start time and video file.', 'Aucune image trouvée. Vérifiez le début et le fichier vidéo.'],
  ['空間不足，無法合併影片', 'Not enough disk space to merge video.', 'Espace disque insuffisant pour assembler la vidéo.'],
  ['輸出畫格數量異常，請重新修復', 'Unexpected output frame count. Try again.', 'Nombre d’images incorrect. Réessayez.'],
  ['無法讀取影片，請確認格式與檔案完整性', 'Cannot read video. Check format and file integrity.', 'Lecture impossible. Vérifiez le format et l’intégrité du fichier.'],
  ['修復失敗，請檢查任務紀錄或改用快速模式', 'Restoration failed. Check the job log or try Fast mode.', 'Échec de la restauration. Consultez le journal ou essayez le mode rapide.'],
  ['任務不存在', 'Job not found.', 'Tâche introuvable.'],
  ['缺少檔名', 'Missing filename.', 'Nom de fichier manquant.'],
  ['請選擇影片檔', 'Choose a video file.', 'Choisissez un fichier vidéo.'],
  ['空間不足，需保留至少 2 GiB', 'Insufficient space. Keep at least 2 GiB free.', 'Espace insuffisant. Gardez au moins 2 Gio libres.'],
  ['無法上傳空檔案', 'Cannot upload an empty file.', 'Impossible d’envoyer un fichier vide.'],
  ['尚未完成', 'Job not finished.', 'Tâche non terminée.'],
  ['模型尚未安裝', 'Model not installed.', 'Modèle non installé.']
];

function initialLanguage() {
  try {
    const saved = localStorage.getItem('film-lab-language');
    if (languages.includes(saved)) return saved;
  } catch { /* Storage may be disabled. */ }
  for (const code of navigator.languages || [navigator.language]) {
    const match = languages.find(lang => lang.split('-')[0] === code.toLowerCase().split('-')[0]);
    if (match) return match;
  }
  return 'en';
}
let language = initialLanguage();

function t(key, ...args) {
  return dictionary[key][languages.indexOf(language)].replace(/\{(\d+)\}/g, (_, n) => args[n]);
}
function translateMessage(text, fallback) {
  if (typeof text !== 'string' || !text) return t(fallback);
  const fetching = text.match(/^face_download(?::(\d+))?$/);
  if (fetching) return t('face_download') + (fetching[1] ? ' · ' + fetching[1] + '%' : '');
  if (['face_download_failed','face_integrity','face_space'].includes(text)) return t(text);
  if (text === '資料夾名稱無效') return t('invalidFolder');
  const frames = text.match(/^多幀修復中 · 第 (\d+)–(\d+) 幀$/);
  if (frames) return t('frames', frames[1], frames[2]);
  const face = text.match(/^人像增強 · 第 (\d+) 幀$/);
  if (face) return t('faceFrame', face[1]);
  if (/^無法使用 .*請檢查本機圖形工作階段/.test(text)) {
    return ['無法使用 GPU，請改用快速修復', 'GPU unavailable. Try Fast mode.', 'GPU indisponible. Essayez le mode rapide.'][languages.indexOf(language)];
  }
  const match = messages.find(row => row[0] === text);
  if (match) return match[languages.indexOf(language)];
  if (language !== 'zh-Hant' && /[\u3400-\u9fff]/.test(text)) return t(fallback);
  return text;
}
