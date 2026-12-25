// Minimal admin panel for the tattoo request / appointment flow
function getApiBase() {
  const stored = localStorage.getItem('API_BASE_URL');
  if (stored) return `${stored.replace(/\/$/, '')}/api`;

  const isLocal =
    window.location.hostname === 'localhost' ||
    window.location.hostname === '127.0.0.1';
  const isLikelyStaticPort =
    window.location.port && window.location.port !== '3000';

  if (isLocal && isLikelyStaticPort) return 'http://127.0.0.1:3000/api';
  return '/api';
}

const API_BASE = getApiBase();

// Yerel (tarayici) tarihini YYYY-MM-DD dondurur. new Date().toISOString()
// KULLANMA — UTC'ye cevirir, gece yarisindan sonraki birkac saat (TR UTC+3)
// bir onceki gunu gosterir. Tarih input'larini "bugun"e set ederken hep bunu kullan.
function todayLocalDateStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function hasStudioAccess(role = getLoggedInStaff()?.role) {
  return role === 'super_admin' || role === 'tech_support';
}

function canAccessIncome(role = getLoggedInStaff()?.role) {
  return role === 'super_admin';
}

// Gelir raporu sekmesi: teknik destek de görür ama tutarlar sunucudan sansürlü gelir.
function canViewIncomeReport(role = getLoggedInStaff()?.role) {
  return hasStudioAccess(role);
}

function canAccessTattooRequests(role = getLoggedInStaff()?.role) {
  return role === 'super_admin' || role === 'staff';
}

function isBookableStaffRole(role) {
  return role !== 'tech_support';
}

const ADMIN_TOKEN_KEY = 'adminToken';
const ADMIN_STAFF_KEY = 'adminStaff';
const ADMIN_REMEMBER_KEY = 'adminRememberMe';
const ADMIN_REMEMBER_PHONE_KEY = 'adminRememberPhone';
const ADMIN_SESSION_ACTIVE_KEY = 'adminSessionActive';
const PWA_INSTALL_DISMISS_KEY = 'adminPwaInstallDismissed';

function isIosDevice() {
  return /iphone|ipad|ipod/i.test(navigator.userAgent);
}

function isAdminStandalone() {
  return window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
}

function getAdminToken() {
  return localStorage.getItem(ADMIN_TOKEN_KEY) || sessionStorage.getItem(ADMIN_TOKEN_KEY) || '';
}

function getAdminStaffRaw() {
  return localStorage.getItem(ADMIN_STAFF_KEY) || sessionStorage.getItem(ADMIN_STAFF_KEY);
}

function getAdminStaff() {
  try {
    return JSON.parse(getAdminStaffRaw() || 'null');
  } catch {
    return null;
  }
}

function getAdminSessionStorage() {
  if (localStorage.getItem(ADMIN_TOKEN_KEY)) return localStorage;
  if (sessionStorage.getItem(ADMIN_TOKEN_KEY)) return sessionStorage;
  return null;
}

function setAdminSession(token, staff, rememberMe) {
  localStorage.removeItem(ADMIN_TOKEN_KEY);
  localStorage.removeItem(ADMIN_STAFF_KEY);
  sessionStorage.removeItem(ADMIN_TOKEN_KEY);
  sessionStorage.removeItem(ADMIN_STAFF_KEY);

  const store = rememberMe ? localStorage : sessionStorage;
  store.setItem(ADMIN_TOKEN_KEY, token);
  store.setItem(ADMIN_STAFF_KEY, JSON.stringify(staff));

  if (rememberMe) {
    localStorage.setItem(ADMIN_REMEMBER_KEY, '1');
  } else {
    localStorage.removeItem(ADMIN_REMEMBER_KEY);
    localStorage.removeItem(ADMIN_REMEMBER_PHONE_KEY);
  }
}

function clearAdminSession({ keepRememberPrefs = false, softLogout = false } = {}) {
  sessionStorage.removeItem(ADMIN_TOKEN_KEY);
  sessionStorage.removeItem(ADMIN_STAFF_KEY);
  sessionStorage.removeItem(ADMIN_SESSION_ACTIVE_KEY);

  if (softLogout && keepRememberPrefs && isAdminRememberMe()) {
    return;
  }

  localStorage.removeItem(ADMIN_TOKEN_KEY);
  localStorage.removeItem(ADMIN_STAFF_KEY);
  if (!keepRememberPrefs) {
    localStorage.removeItem(ADMIN_REMEMBER_KEY);
    localStorage.removeItem(ADMIN_REMEMBER_PHONE_KEY);
  }
}

function hasRememberSession() {
  return isAdminRememberMe() && !!getAdminToken() && !!getAdminStaffRaw();
}

function updateLoginModeUI() {
  const quickWrap = $('login-quick-wrap');
  const loginForm = $('login-form');
  if (!quickWrap || !loginForm) return;

  if (hasRememberSession()) {
    const staff = getAdminStaff();
    const phone = localStorage.getItem(ADMIN_REMEMBER_PHONE_KEY) || '';
    if ($('login-quick-name')) $('login-quick-name').textContent = staff?.name || 'Admin';
    if ($('login-quick-phone')) {
      $('login-quick-phone').textContent = phone ? formatPhonePretty(phone) : '';
    }
    quickWrap.style.display = 'block';
    loginForm.style.display = 'none';
  } else {
    quickWrap.style.display = 'none';
    loginForm.style.display = '';
    initRememberMeForm();
  }
}

function isAdminRememberMe() {
  return localStorage.getItem(ADMIN_REMEMBER_KEY) === '1';
}

function syncRememberCheckboxUI() {
  const cb = $('login-remember-me');
  const wrap = $('login-remember-wrap');
  if (!cb || !wrap) return;
  wrap.classList.toggle('is-checked', cb.checked);
  wrap.setAttribute('aria-pressed', cb.checked ? 'true' : 'false');
}

function initRememberMeForm() {
  const remember = isAdminRememberMe() || (isAdminStandalone() && !getAdminToken());
  const phone = localStorage.getItem(ADMIN_REMEMBER_PHONE_KEY) || '';
  if ($('login-remember-me')) $('login-remember-me').checked = remember;
  if ($('login-phone') && phone) $('login-phone').value = phone;
  syncRememberCheckboxUI();
}

function initRememberMeToggle() {
  const wrap = $('login-remember-wrap');
  const cb = $('login-remember-me');
  if (!wrap || !cb || wrap.dataset.bound === '1') return;
  wrap.dataset.bound = '1';

  const toggleRemember = () => {
    cb.checked = !cb.checked;
    syncRememberCheckboxUI();
  };

  wrap.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    toggleRemember();
  });

  wrap.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      toggleRemember();
    }
  });

  syncRememberCheckboxUI();
}

function persistAdminStaff(staff) {
  const store = getAdminSessionStorage() || localStorage;
  store.setItem(ADMIN_STAFF_KEY, JSON.stringify(staff));
}

function $(id) { return document.getElementById(id); }

// =============================================
// CUSTOM MODAL HELPERS (prompt / confirm yerine)
// =============================================
let _promptResolve  = null;
let _confirmResolve = null;

function customPrompt(title, desc, defaultValue = '') {
  return new Promise((resolve) => {
    _promptResolve = resolve;
    const overlay = $('custom-prompt-overlay');
    $('custom-prompt-title').textContent = title;
    $('custom-prompt-desc').textContent = desc;
    const input = $('custom-prompt-input');
    input.value = defaultValue;
    overlay.style.display = 'flex';
    setTimeout(() => input.focus(), 50);
    input.onkeydown = (e) => { if (e.key === 'Enter') customPromptResolve(input.value); };
  });
}

function customPromptResolve(value) {
  $('custom-prompt-overlay').style.display = 'none';
  if (_promptResolve) { _promptResolve(value); _promptResolve = null; }
}

function customConfirm(title, message) {
  return new Promise((resolve) => {
    _confirmResolve = resolve;
    $('custom-confirm-title').textContent = title;
    $('custom-confirm-message').textContent = message;
    $('custom-confirm-overlay').style.display = 'flex';
  });
}

function customConfirmResolve(value) {
  $('custom-confirm-overlay').style.display = 'none';
  if (_confirmResolve) { _confirmResolve(value); _confirmResolve = null; }
}

// Manuel randevu: numara başka adla kayıtlı. Sonuç: true = güncelle,
// false = kayıttaki adı koru, null = forma dön.
let _nameMismatchResolve = null;

function askNameMismatch(contact, oldFull, newFull) {
  return new Promise((resolve) => {
    _nameMismatchResolve = resolve;
    $('name-mismatch-contact').textContent = contact;
    $('name-mismatch-old').textContent = oldFull;
    $('name-mismatch-new').textContent = newFull;
    $('name-mismatch-overlay').style.display = 'flex';
  });
}

function resolveNameMismatch(value) {
  $('name-mismatch-overlay').style.display = 'none';
  if (_nameMismatchResolve) { _nameMismatchResolve(value); _nameMismatchResolve = null; }
}
window.resolveNameMismatch = resolveNameMismatch;

const TATTOO_REQUEST_SIZES = [
  'Minimal (2–5 cm)',
  'Küçük - Orta (5–10 cm)',
  'Orta (10–20 cm)',
  'Büyük (20 cm ve üzeri)',
  'Tam Bölge (Sleeve/Back)',
];

let _editTattooRequestId = null;
let _editTattooRequestArea = '';
let _tattooConfigRegions = null;

async function loadAdminTattooRegions() {
  if (_tattooConfigRegions) return _tattooConfigRegions;
  const { ok, data } = await apiCall('/tattoo-config', { method: 'GET' });
  _tattooConfigRegions = ok && data.success && Array.isArray(data.regions)
    ? data.regions
    : [
      { id: 'head', label: 'Baş / ense' },
      { id: 'neck', label: 'Boyun' },
      { id: 'chest', label: 'Göğüs' },
      { id: 'ribs', label: 'Kaburga' },
      { id: 'stomach', label: 'Karın' },
      { id: 'back_upper', label: 'Üst sırt' },
      { id: 'back_lower', label: 'Alt sırt / bel' },
      { id: 'shoulder', label: 'Omuz' },
      { id: 'upper_arm', label: 'Üst kol' },
      { id: 'forearm', label: 'Ön kol' },
      { id: 'wrist', label: 'Bilek' },
      { id: 'hand', label: 'El / parmak' },
      { id: 'thigh', label: 'Uyluk' },
      { id: 'knee', label: 'Diz' },
      { id: 'calf', label: 'Baldır' },
      { id: 'ankle', label: 'Ayak bileği' },
      { id: 'foot', label: 'Ayak üstü' },
    ];
  return _tattooConfigRegions;
}

async function openEditTattooRequestModal(tr) {
  _editTattooRequestId = tr.id;
  _editTattooRequestArea = tr.body_area || '';
  const regions = await loadAdminTattooRegions();
  const regionSel = $('tr-edit-region');
  const sizeSel = $('tr-edit-size');
  const descEl = $('tr-edit-description');
  const errEl = $('tr-edit-error');
  if (!regionSel || !sizeSel) return;

  regionSel.innerHTML = '<option value="">Seçilmedi</option>';
  regions.forEach((region) => {
    const opt = document.createElement('option');
    opt.value = region.id;
    opt.textContent = region.label;
    regionSel.appendChild(opt);
  });

  const currentRegion = (tr.body_region || '').trim();
  const matched = regions.find((r) => r.id === currentRegion)
    || regions.find((r) => r.label === (tr.body_area || '').trim());
  if (matched) {
    regionSel.value = matched.id;
  } else if (tr.body_area) {
    const custom = document.createElement('option');
    custom.value = '__keep__';
    custom.textContent = tr.body_area;
    regionSel.appendChild(custom);
    regionSel.value = '__keep__';
  }

  const sizes = [...TATTOO_REQUEST_SIZES];
  if (tr.size && !sizes.includes(tr.size)) sizes.unshift(tr.size);
  sizeSel.innerHTML = '<option value="">Seçilmedi</option>';
  sizes.forEach((sz) => {
    const opt = document.createElement('option');
    opt.value = sz;
    opt.textContent = sz;
    sizeSel.appendChild(opt);
  });
  if (tr.size) sizeSel.value = tr.size;

  if (descEl) descEl.value = tr.description || '';
  if (errEl) { errEl.textContent = ''; errEl.style.display = 'none'; }
  $('tr-edit-overlay').style.display = 'flex';
  setTimeout(() => regionSel.focus(), 50);
}

function closeEditTattooRequestModal() {
  $('tr-edit-overlay').style.display = 'none';
  _editTattooRequestId = null;
}

async function submitEditTattooRequest() {
  if (!_editTattooRequestId) return;
  const errEl = $('tr-edit-error');
  const btn = $('tr-edit-save-btn');
  const regionVal = $('tr-edit-region')?.value || '';
  const size = $('tr-edit-size')?.value || '';
  const description = ($('tr-edit-description')?.value || '').trim();

  const body = { size, description };
  if (regionVal === '__keep__') {
    body.body_area = _editTattooRequestArea;
  } else if (regionVal) {
    body.body_region = regionVal;
  } else {
    body.body_region = '';
    body.body_area = '';
  }

  if (btn) btn.disabled = true;
  if (errEl) errEl.style.display = 'none';
  try {
    const { ok, data } = await apiCall(`/admin/tattoo-requests/${_editTattooRequestId}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    });
    if (!ok || !data.success) {
      if (errEl) {
        errEl.textContent = data?.message || 'Talep güncellenemedi';
        errEl.style.display = 'block';
      } else {
        showToast(data?.message || 'Talep güncellenemedi', 'error');
      }
      return;
    }
    showToast(data.message || 'Talep güncellendi', 'success');
    closeEditTattooRequestModal();
    await reloadNewTattooRequestPages();
  } finally {
    if (btn) btn.disabled = false;
  }
}

// Time-off form modal
let _timeOffResolve = null;

function openTimeOffFormModal() {
  return new Promise((resolve) => {
    _timeOffResolve = resolve;
    const overlay = $('time-off-form-overlay');
    $('tof-date').value = todayLocalDateStr();
    $('tof-fullday').checked = true;
    $('tof-time-range').style.display = 'none';
    $('tof-reason').value = '';
    overlay.style.display = 'flex';

    $('tof-fullday').onchange = function() {
      $('tof-time-range').style.display = this.checked ? 'none' : 'flex';
    };
  });
}

function closeTimeOffFormModal() {
  $('time-off-form-overlay').style.display = 'none';
  if (_timeOffResolve) { _timeOffResolve(null); _timeOffResolve = null; }
}

function submitTimeOffForm() {
  const date = $('tof-date').value;
  if (!date) return;
  const fullDay = $('tof-fullday').checked;
  const result = {
    date,
    off_date: date,
    start_time: fullDay ? null : ($('tof-start').value || '14:00'),
    end_time: fullDay ? null : ($('tof-end').value || '16:00'),
    reason: $('tof-reason').value || '',
  };
  $('time-off-form-overlay').style.display = 'none';
  if (_timeOffResolve) { _timeOffResolve(result); _timeOffResolve = null; }
}

function showToast(message, type = 'success') {
  const toast = $('toast');
  if (!toast) return;
  toast.textContent = message;
  toast.className = `toast ${type} show`;
  setTimeout(() => toast.classList.remove('show'), 3000);
}

function roleLabel(role) {
  if (role === 'super_admin') return 'Super Admin';
  if (role === 'tech_support') return 'Teknik Destek';
  return 'Personel Sanatçı';
}

function parseTrMobile(value) {
  let d = String(value || '').replace(/\D/g, '');
  if (d.startsWith('90')) d = d.slice(2);
  if (d.startsWith('0')) d = d.replace(/^0+/, '');
  return /^5\d{9}$/.test(d) ? d : '';
}

function normalizePhone10(phone) {
  return parseTrMobile(phone);
}

function bindTrMobileInput(el) {
  if (!el || el.dataset.trMobileBound === '1') return;
  el.dataset.trMobileBound = '1';
  el.setAttribute('inputmode', 'numeric');
  el.setAttribute('maxlength', '10');
  el.addEventListener('input', () => {
    const parsed = parseTrMobile(el.value);
    if (parsed) {
      el.value = parsed;
      return;
    }
    let d = String(el.value || '').replace(/\D/g, '');
    if (d.startsWith('90')) d = d.slice(2);
    if (d.startsWith('0')) d = d.replace(/^0+/, '');
    el.value = d.slice(0, 10);
  });
}

/** Randevu formlarındaki telefon alanı: ülke kodu seçicili (country-phone.js). */
function apptPhoneField(id) {
  return window.CountryPhone.mount($(id));
}

/** Kayıtlı müşteri numarasını, telefon alanının `key` biçimine çevirir. */
function customerPhoneKey(phone) {
  const { code, text } = window.CountryPhone.split(phone);
  return window.CountryPhone.evaluate(code, text).key;
}

/** "1500", "1.500", "1.500,50" -> sayı. Boş -> null, anlaşılmayan yazım -> NaN. */
function parsePriceInput(value) {
  const v = String(value || '').replace(/[\s₺]|TL/gi, '');
  if (!v) return null;
  if (/^\d+$/.test(v)) return Number(v);
  if (/^[1-9]\d{0,2}(\.\d{3})+(,\d{1,2})?$/.test(v)) return Number(v.replace(/\./g, '').replace(',', '.'));
  if (/^[1-9]\d{0,2}(,\d{3})+$/.test(v)) return Number(v.replace(/,/g, ''));
  if (/^\d+[.,]\d{1,2}$/.test(v)) return Number(v.replace(',', '.'));
  return NaN;
}

function formatPriceInput(price) {
  const n = Number(price);
  return n > 0 ? n.toLocaleString('tr-TR', { maximumFractionDigits: 2 }) : '';
}

function updateSidebarStaffInfo(partial) {
  const staff = getAdminStaff();
  if (!staff) return;
  const next = { ...staff, ...partial };
  persistAdminStaff(next);

  if ($('user-name')) $('user-name').textContent = next.name || '-';
  if ($('user-role')) $('user-role').textContent = roleLabel(next.role);
  setRoleVisibility(next.role);
}

function passwordsTooSimilar(oldPassword, newPassword) {
  if (!oldPassword || !newPassword) return false;
  const oldPw = oldPassword.trim();
  const newPw = newPassword.trim();
  if (oldPw === newPw) return true;
  if (oldPw.toLowerCase() === newPw.toLowerCase()) return true;
  const oldLow = oldPw.toLowerCase();
  const newLow = newPw.toLowerCase();
  if (oldLow.length >= 3 && newLow.includes(oldLow)) return true;
  if (newLow.length >= 3 && oldLow.includes(newLow)) return true;
  return false;
}

function openProfileModal() {
  const staff = getLoggedInStaff();
  if (!staff) {
    showToast('Oturum bilgisi bulunamadı', 'error');
    return;
  }

  const nameEl = $('profile-name');
  const roleEl = $('profile-role');
  if (nameEl) nameEl.textContent = staff.name || '-';
  if (roleEl) roleEl.textContent = roleLabel(staff.role);

  const errEl = $('password-error');
  if (errEl) errEl.textContent = '';
  $('change-password-form')?.reset();

  const igErr = $('instagram-profile-error');
  if (igErr) igErr.textContent = '';
  const igInput = $('profile-instagram-url');
  if (igInput) igInput.value = '';

  const overlay = $('profile-overlay');
  if (overlay) overlay.style.display = 'flex';

  apiCall('/admin/me', { method: 'GET' }).then(({ ok, data }) => {
    if (!ok || !data.success || !igInput) return;
    igInput.value = data.staff?.instagram_url || '';
  });
}

function closeProfileModal() {
  const overlay = $('profile-overlay');
  if (overlay) overlay.style.display = 'none';
  $('change-password-form')?.reset();
  $('instagram-profile-form')?.reset();
  const errEl = $('password-error');
  if (errEl) errEl.textContent = '';
  const igErr = $('instagram-profile-error');
  if (igErr) igErr.textContent = '';
}

async function submitInstagramProfile(e) {
  e.preventDefault();
  const errEl = $('instagram-profile-error');
  if (errEl) errEl.textContent = '';

  const instagramUrl = ($('profile-instagram-url')?.value || '').trim();

  const { ok, data } = await apiCall('/admin/my-profile', {
    method: 'PATCH',
    body: JSON.stringify({ instagram_url: instagramUrl }),
  });

  if (!ok || !data.success) {
    if (errEl) errEl.textContent = data?.message || 'Instagram linki kaydedilemedi';
    return;
  }

  showToast(data.message || 'Instagram linki kaydedildi', 'success');
  if ($('profile-instagram-url')) {
    $('profile-instagram-url').value = data.instagram_url || '';
  }
}

async function submitChangePassword(e) {
  e.preventDefault();
  const errEl = $('password-error');
  if (errEl) errEl.textContent = '';

  const oldPassword = ($('old-password')?.value || '').trim();
  const newPassword = ($('new-password')?.value || '').trim();
  const confirmPassword = ($('confirm-password')?.value || '').trim();

  if (!oldPassword || !newPassword || !confirmPassword) {
    if (errEl) errEl.textContent = 'Tüm alanları doldurun';
    return;
  }
  if (newPassword.length < 6) {
    if (errEl) errEl.textContent = 'Yeni şifre en az 6 karakter olmalı';
    return;
  }
  if (newPassword !== confirmPassword) {
    if (errEl) errEl.textContent = 'Yeni şifreler eşleşmiyor';
    return;
  }
  if (passwordsTooSimilar(oldPassword, newPassword)) {
    if (errEl) errEl.textContent = 'Yeni şifre mevcut şifre ile aynı veya çok benzer olamaz';
    return;
  }

  const { ok, data } = await apiCall('/admin/change-password', {
    method: 'POST',
    body: JSON.stringify({
      old_password: oldPassword,
      new_password: newPassword,
      confirm_password: confirmPassword,
    }),
  });

  if (!ok || !data.success) {
    if (errEl) errEl.textContent = data?.message || 'Şifre değiştirilemedi';
    return;
  }

  // Sunucu, sifre degisince eski token'lari gecersiz kilar (token_version++)
  // ve bu istegin kendi oturumu kopmasin diye taze bir token doner —
  // mevcut depoya (localStorage/sessionStorage) yerinde yazilir.
  if (data.token) {
    const store = getAdminSessionStorage();
    if (store) store.setItem(ADMIN_TOKEN_KEY, data.token);
  }

  showToast(data.message || 'Şifre başarıyla değiştirildi', 'success');
  closeProfileModal();
}

// =============================================
// SESSION / INACTIVITY TIMEOUT (30 dakika)
// =============================================
const SESSION_TIMEOUT_MS  = 30 * 60 * 1000;  // 30 dakika
const SESSION_WARNING_SEC = 60;               // Uyarı kaç saniye önce gelsin

let _inactivityTimer   = null;
let _warningTimer      = null;
let _countdownInterval = null;

function resetInactivityTimer() {
  clearTimeout(_inactivityTimer);
  clearTimeout(_warningTimer);
  // Uyarı modalı açıksa kapat
  const overlay = $('session-timeout-overlay');
  if (overlay && overlay.style.display !== 'none') return; // Uyarı gösteriliyorsa timer sıfırlama

  // (30 dk - 60 sn) sonra uyarıyı göster
  _warningTimer = setTimeout(showSessionWarning, SESSION_TIMEOUT_MS - SESSION_WARNING_SEC * 1000);
  // 30 dk sonra çıkış yap
  _inactivityTimer = setTimeout(sessionLogoutNow, SESSION_TIMEOUT_MS);
}

function showSessionWarning() {
  const overlay = $('session-timeout-overlay');
  if (!overlay) return;
  overlay.style.display = 'flex';
  let secs = SESSION_WARNING_SEC;
  $('session-countdown').textContent = secs;
  clearInterval(_countdownInterval);
  _countdownInterval = setInterval(() => {
    secs--;
    const el = $('session-countdown');
    if (el) el.textContent = secs;
    if (secs <= 0) clearInterval(_countdownInterval);
  }, 1000);
}

function sessionExtend() {
  clearInterval(_countdownInterval);
  const overlay = $('session-timeout-overlay');
  if (overlay) overlay.style.display = 'none';
  resetInactivityTimer();
}

function sessionLogoutNow() {
  clearTimeout(_inactivityTimer);
  clearTimeout(_warningTimer);
  clearInterval(_countdownInterval);
  const overlay = $('session-timeout-overlay');
  if (overlay) overlay.style.display = 'none';
  logout({ soft: isAdminRememberMe() });
}

function startInactivityWatcher() {
  ['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll', 'click'].forEach((evt) => {
    document.addEventListener(evt, () => {
      // Sadece uyarı yokken timer'ı sıfırla
      const overlay = $('session-timeout-overlay');
      if (!overlay || overlay.style.display === 'none') resetInactivityTimer();
    }, { passive: true });
  });
  resetInactivityTimer();
}

function stopInactivityWatcher() {
  clearTimeout(_inactivityTimer);
  clearTimeout(_warningTimer);
  clearInterval(_countdownInterval);
}

// =============================================
// GENEL BEKLEME MODALI
// =============================================
// Kaydet/sil/güncelle (GET olmayan) istekleri BUSY_DELAY_MS'den uzun sürerse
// "İşleniyor" modalı açılır; hızlı işlemlerde hiç görünmez (yanıp sönmesin).
// Kendi bekleme modalı açık olan akışlar (manuel randevu, durum değiştirme)
// ve arka plan istekleri (bildirim okundu vb.) için gösterilmez.
const BUSY_DELAY_MS = 400;
const OWN_BUSY_OVERLAYS = ['manual-appt-creating-overlay', 'appt-status-updating-overlay'];
let _busyCount = 0;
let _busyTimer = null;

function isOwnBusyOverlayVisible() {
  return OWN_BUSY_OVERLAYS.some((id) => {
    const el = $(id);
    return el && el.style.display && el.style.display !== 'none';
  });
}

function beginBusy(title) {
  _busyCount += 1;
  if (_busyCount > 1) return;
  clearTimeout(_busyTimer);
  _busyTimer = setTimeout(() => {
    if (_busyCount < 1 || isOwnBusyOverlayVisible()) return;
    const t = $('global-busy-title');
    if (t) t.textContent = title || 'İşleniyor';
    const el = $('global-busy-overlay');
    if (el) el.style.display = 'flex';
  }, BUSY_DELAY_MS);
}

function endBusy() {
  _busyCount = Math.max(0, _busyCount - 1);
  if (_busyCount > 0) return;
  clearTimeout(_busyTimer);
  const el = $('global-busy-overlay');
  if (el) el.style.display = 'none';
}

const BUSY_TITLE_BY_METHOD = {
  DELETE: 'Siliniyor',
  POST: 'Kaydediliyor',
  PUT: 'Güncelleniyor',
  PATCH: 'Güncelleniyor',
};

// =============================================
// API CALL
// =============================================
async function apiCall(endpoint, options = {}) {
  const method = String(options.method || 'GET').toUpperCase();
  const showBusy = method !== 'GET' && !options.noBusy;
  if (!showBusy) return apiCallInner(endpoint, options);
  beginBusy(options.busyTitle || BUSY_TITLE_BY_METHOD[method]);
  try {
    return await apiCallInner(endpoint, options);
  } finally {
    endBusy();
  }
}

async function apiCallInner(endpoint, options = {}) {
  if (!navigator.onLine) {
    showToast('İnternet yok — bu işlem çevrimiçi gerekir', 'error');
    return { ok: false, status: 0, data: { success: false, message: 'İnternet bağlantısı yok', networkError: true } };
  }

  const token = getAdminToken();
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  // timeoutMs verilirse istek o süre sonunda iptal edilir (mobilde aracı
  // sunucu/Cloudflare bağlantısı takılırsa dakikalarca beklenmesin).
  const { timeoutMs, silentNetworkError, noBusy, busyTitle, ...fetchOptions } = options;
  const controller = timeoutMs ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;

  let res;
  try {
    res = await fetch(`${API_BASE}${endpoint}`, {
      ...fetchOptions,
      headers,
      ...(controller ? { signal: controller.signal } : {}),
    });
  } catch (err) {
    const timedOut = err?.name === 'AbortError';
    if (!silentNetworkError) {
      showToast(timedOut
        ? 'Sunucu zamanında yanıt vermedi. Bağlantınızı kontrol edin.'
        : 'Sunucuya ulaşılamadı. Bağlantınızı kontrol edin.', 'error');
    }
    return {
      ok: false,
      status: 0,
      data: {
        success: false,
        message: timedOut
          ? 'Sunucu zamanında yanıt vermedi. Bağlantınızı kontrol edin.'
          : 'Sunucuya ulaşılamadı. Bağlantınızı kontrol edin.',
        networkError: true,
      },
    };
  } finally {
    if (timer) clearTimeout(timer);
  }
  let data = await res.json().catch(() => null);
  if (!data) {
    // JSON olmayan cevap: genelde Cloudflare/nginx hata sayfası (502, 522, 524...).
    console.warn(`API JSON olmayan yanıt: ${endpoint} HTTP ${res.status}`);
    data = {
      success: false,
      message: `Sunucu yanıtı okunamadı (HTTP ${res.status}). Bağlantınızı kontrol edip tekrar deneyin.`,
      networkError: res.status >= 500,
    };
  }

  // 401 gelirse token geçersiz/süresi dolmuş — login ekranına at
  if (res.status === 401 && endpoint !== '/admin/login') {
    stopInactivityWatcher();
    clearAdminSession({ keepRememberPrefs: true });
    setPage(false);
    updateLoginModeUI();
    return { ok: false, status: 401, data };
  }

  return { ok: res.ok, status: res.status, data };
}

// =========================
// STAFF MODAL (create/edit)
// =========================

let staffModalState = { mode: 'create', staffId: null };
// Google Takvim renk tablosu (GET /admin/staff ile gelir) ve formdaki seçilebilir renkler.
let staffColorTable = [];
let staffColorChoices = [];

function staffColorInfo(colorId) {
  return staffColorTable.find((c) => String(c.id) === String(colorId)) || null;
}

function safeHexColor(hex) {
  return /^#[0-9A-Fa-f]{6}$/.test(String(hex || '')) ? hex : '#888888';
}

function staffFormRole() {
  return ($('staff-role-select')?.value || $('staff-role')?.value || 'staff').trim();
}

// Rol'e göre alanlar: teknik destek takvimde randevu almaz (renk yok); kazanç yüzdesi yalnızca
// personel sanatçı için ve yalnızca süper admin görür/değiştirir.
function updateStaffFormRoleFields() {
  const role = staffFormRole();
  const colorGroup = $('staff-color-group');
  if (colorGroup) colorGroup.style.display = role === 'tech_support' ? 'none' : '';
  const commissionGroup = $('staff-commission-group');
  if (commissionGroup) commissionGroup.style.display = (role === 'staff' && canAccessIncome()) ? '' : 'none';
}

function setStaffCommissionValue(percent) {
  const value = [30, 50, 70].includes(Number(percent)) ? Number(percent) : 50;
  if ($('staff-commission')) $('staff-commission').value = String(value);
  document.querySelectorAll('#staff-commission-buttons .percent-btn').forEach((btn) => {
    btn.classList.toggle('active', Number(btn.getAttribute('data-percent')) === value);
  });
}

function updateStaffColorHint() {
  const hint = $('staff-color-hint');
  if (!hint) return;
  const selected = $('staff-color-id')?.value || '';
  const choice = staffColorChoices.find((c) => String(c.id) === String(selected));
  if (choice && choice.in_use_by && choice.in_use_by.length) {
    hint.textContent = `Bu renk ${choice.in_use_by.join(', ')} tarafından kullanılıyor; kaydederken onay istenecek.`;
    hint.classList.add('warn');
  } else {
    hint.textContent = "Google Takvim'de bu personelin randevuları bu renkte görünür.";
    hint.classList.remove('warn');
  }
}

function renderStaffColorGrid() {
  const grid = $('staff-color-grid');
  if (!grid) return;
  const selected = $('staff-color-id')?.value || '';
  if (!staffColorChoices.length) {
    grid.innerHTML = '<span class="color-loading">Renkler alınamadı</span>';
    return;
  }
  grid.innerHTML = staffColorChoices.map((c) => {
    const used = (c.in_use_by || []).length ? `<small class="color-used">${escapeHtml(c.in_use_by.join(', '))}</small>` : '';
    return `
      <button type="button" class="color-swatch-btn ${String(c.id) === String(selected) ? 'selected' : ''}"
              data-color-id="${escapeHtml(String(c.id))}" role="radio" aria-checked="${String(c.id) === String(selected)}">
        <span class="color-dot" style="background:${safeHexColor(c.hex)}"></span>
        <span class="color-meta"><span>${escapeHtml(c.name_tr)}</span>${used}</span>
      </button>`;
  }).join('');
  grid.querySelectorAll('.color-swatch-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if ($('staff-color-id')) $('staff-color-id').value = btn.getAttribute('data-color-id');
      renderStaffColorGrid();
      updateStaffColorHint();
    });
  });
}

async function loadStaffColorChoices(excludeStaffId, selectedId) {
  const grid = $('staff-color-grid');
  if (grid) grid.innerHTML = '<span class="color-loading">Renkler yükleniyor...</span>';
  const qs = excludeStaffId ? `?exclude_staff_id=${encodeURIComponent(String(excludeStaffId))}` : '';
  const { ok, data } = await apiCall(`/admin/calendar-colors${qs}`, { method: 'GET' });
  staffColorChoices = (ok && data.success) ? (data.colors || []) : [];
  let value = selectedId || '';
  // Yeni personelde kimsenin kullanmadığı ilk rengi öner.
  if (!value) {
    const free = staffColorChoices.find((c) => !(c.in_use_by || []).length);
    value = free ? String(free.id) : '';
  }
  if ($('staff-color-id')) $('staff-color-id').value = value;
  renderStaffColorGrid();
  updateStaffColorHint();
}
let staffPhotoData = undefined;
let staffPhotoChanged = false;

function resetStaffPhotoPreview(photoUrl) {
  const img = $('staff-photo-img');
  const icon = $('staff-photo-icon');
  const removeBtn = $('staff-photo-remove-btn');
  const input = $('staff-photo-input');
  if (input) input.value = '';

  if (photoUrl) {
    if (img) {
      img.src = photoUrl;
      img.style.display = 'block';
    }
    if (icon) icon.style.display = 'none';
    if (removeBtn) removeBtn.style.display = '';
  } else {
    if (img) {
      img.src = '';
      img.style.display = 'none';
    }
    if (icon) icon.style.display = '';
    if (removeBtn) removeBtn.style.display = 'none';
  }
}

function setStaffPhotoFromFile(file) {
  if (!file) return;
  if (!file.type.startsWith('image/')) {
    showToast('Geçerli bir görsel dosyası seçin', 'error');
    return;
  }
  if (file.size > 2 * 1024 * 1024) {
    showToast('Fotoğraf en fazla 2 MB olabilir', 'error');
    return;
  }

  const reader = new FileReader();
  reader.onload = () => {
    staffPhotoData = reader.result;
    staffPhotoChanged = true;
    resetStaffPhotoPreview(staffPhotoData);
  };
  reader.onerror = () => showToast('Fotoğraf okunamadı', 'error');
  reader.readAsDataURL(file);
}

function closeStaffModal() {
  const overlay = $('staff-modal-overlay');
  if (overlay) overlay.style.display = 'none';
  $('staff-error').textContent = '';
  $('staff-id').value = '';
  $('staff-name').value = '';
  $('staff-phone').value = '';
  $('staff-password').value = '';
  $('staff-role').value = 'staff';
  if ($('staff-instagram-url')) $('staff-instagram-url').value = '';
  if ($('staff-calendar-aliases')) $('staff-calendar-aliases').value = '';
  staffPhotoData = undefined;
  staffPhotoChanged = false;
  resetStaffPhotoPreview(null);
}

function openStaffModal({ mode, staff } = { mode: 'create', staff: null }) {
  staffModalState = { mode, staffId: staff?.id ?? null };

  const overlay = $('staff-modal-overlay');
  const title = $('staff-modal-title');
  const idEl = $('staff-id');
  const nameEl = $('staff-name');
  const phoneEl = $('staff-phone');
  const passEl = $('staff-password');
  const roleEl = $('staff-role');
  const roleSelectEl = $('staff-role-select');

  if (title) {
    title.innerHTML = mode === 'edit'
      ? '<i class="fas fa-user-pen"></i> Personeli Düzenle'
      : '<i class="fas fa-user-plus"></i> Yeni Personel';
  }

  if (idEl) idEl.value = staff?.id ? String(staff.id) : '';
  if (nameEl) nameEl.value = staff?.name || '';
  if (phoneEl) phoneEl.value = staff?.phone || '';
  if (passEl) passEl.value = '';
  if (roleEl) roleEl.value = staff?.role || 'staff';
  if (roleSelectEl) {
    const superOpt = [...roleSelectEl.options].find((o) => o.value === 'super_admin');
    if (superOpt) {
      const allowSuper = canAccessIncome();
      superOpt.hidden = !allowSuper;
      superOpt.disabled = !allowSuper;
    }
    const wanted = staff?.role || 'staff';
    const canSelect = [...roleSelectEl.options].some((o) => o.value === wanted && !o.disabled);
    roleSelectEl.value = canSelect ? wanted : 'staff';
    roleEl.value = roleSelectEl.value;
  }
  if ($('staff-instagram-url')) $('staff-instagram-url').value = staff?.instagram_url || '';
  if ($('staff-calendar-aliases')) {
    const aliases = Array.isArray(staff?.calendar_aliases) ? staff.calendar_aliases : [];
    $('staff-calendar-aliases').value = aliases.join(', ');
  }

  staffPhotoData = undefined;
  staffPhotoChanged = false;
  resetStaffPhotoPreview(staff?.profile_photo || null);

  // Takvim rengi ve kazanç yüzdesi
  setStaffCommissionValue(staff?.commission_percent || 50);
  updateStaffFormRoleFields();
  loadStaffColorChoices(staff?.id ?? null, staff?.calendar_color_id || '');

  if (overlay) overlay.style.display = 'flex';
}

function setPage(loggedIn) {
  $('login-page').style.display = loggedIn ? 'none' : 'block';
  $('dashboard-page').style.display = loggedIn ? 'block' : 'none';
  // Footer sadece login ekranında görünsün
  const footer = document.querySelector('.dev-footer');
  if (footer) footer.style.display = loggedIn ? 'none' : 'block';
}

function showSection(page) {
  if (page !== 'api-settings') stopWapioStatusPolling();
  document.querySelectorAll('.nav-item').forEach((i) => i.classList.remove('active'));
  document.querySelectorAll('.content-section').forEach((s) => (s.style.display = 'none'));

  const nav = document.querySelector(`.nav-item[data-page="${page}"]`);
  if (nav) nav.classList.add('active');

  const sec = $(`section-${page}`);
  if (sec) sec.style.display = 'block';
}

function setRoleVisibility(role) {
  const studio = hasStudioAccess(role);
  const income = canAccessIncome(role);
  const tattoo = canAccessTattooRequests(role);

  document.querySelectorAll('.super-admin-only').forEach((el) => {
    const page = el.getAttribute('data-page');
    const incomeOnly = page === 'reports' || el.classList.contains('income-only');
    const tattooOnly = page === 'all-tattoo-requests' || el.classList.contains('tattoo-request-nav');
    const ownerHoursOnly = page === 'schedule' || el.classList.contains('owner-hours-only');
    let show = studio;
    if (incomeOnly) show = page === 'reports' ? canViewIncomeReport(role) : income;
    if (tattooOnly) show = role === 'super_admin';
    if (ownerHoursOnly) show = role === 'super_admin';
    el.style.display = show ? '' : 'none';
  });

  document.querySelectorAll('.tattoo-request-nav').forEach((el) => {
    if (el.classList.contains('super-admin-only')) return;
    el.style.display = tattoo ? '' : 'none';
  });
}

function formatTodayDdMmYyyy() {
  const d = new Date();
  const dd = String(d.getDate()).padStart(2, '0');
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const yyyy = String(d.getFullYear());
  return `${dd}.${mm}.${yyyy}`;
}

function statusText(status) {
  const map = {
    pending: 'Bekliyor',
    confirmed: 'Onaylandı',
    completed: 'Tamamlandı',
    cancelled: 'İptal',
  };
  return map[status] || status || '-';
}

function appointmentSourceKey(source) {
  const key = String(source || 'admin').toLowerCase();
  return ['customer', 'admin', 'google', 'off_day'].includes(key) ? key : 'admin';
}

function appointmentSourceText(source) {
  const map = {
    customer: 'Müşteri',
    admin: 'Admin',
    google: 'Google',
    off_day: 'Off Day',
  };
  return map[appointmentSourceKey(source)];
}

function appointmentSourceBadgeHtml(source) {
  const key = appointmentSourceKey(source);
  return `<span class="source-badge source-${key}">${escapeHtml(appointmentSourceText(key))}</span>`;
}

const APT_STATUS_OPTIONS = [
  { value: 'confirmed', label: 'Onaylandı' },
  { value: 'completed', label: 'Tamamlandı' },
  { value: 'cancelled', label: 'İptal' },
];

function isAppointmentStartInFuture(appointment) {
  if (!appointment) return false;
  if (typeof appointment.can_complete === 'boolean') {
    return !appointment.can_complete;
  }
  const dateStr = String(appointment.date || '');
  const timeStr = String(appointment.time || '00:00').slice(0, 5);
  const [d, m, y] = dateStr.split('.');
  const [hh, mm] = timeStr.split(':');
  if (!d || !m || !y) return false;
  const pad = (n) => String(n).padStart(2, '0');
  const iso = `${y}-${pad(m)}-${pad(d)}T${pad(hh || 0)}:${pad(mm || 0)}:00+03:00`;
  const start = new Date(iso);
  if (Number.isNaN(start.getTime())) return false;
  return start.getTime() > Date.now();
}

let _apptDataById = {};

function renderAppointmentStatusControls(appointmentId, currentStatus, appointment) {
  const futureStart = isAppointmentStartInFuture(appointment);
  const sourceKey = appointmentSourceKey(appointment && appointment.source);
  const price = parseFloat(appointment && appointment.price ? appointment.price : 0) || 0;
  if (appointment) _apptDataById[appointmentId] = appointment;
  const buttons = APT_STATUS_OPTIONS.map((opt) => {
    const isCurrent = opt.value === currentStatus;
    const blockComplete = opt.value === 'completed' && futureStart && !isCurrent;
    const disabled = isCurrent || blockComplete;
    const extraClass = blockComplete ? ' is-blocked' : '';
    const title = blockComplete
      ? ' title="Randevu saati gelmeden tamamlandı işaretlenemez"'
      : '';
    return `<button type="button" class="apt-status-btn${isCurrent ? ' is-current' : ''}${extraClass}" data-status-id="${appointmentId}" data-status-val="${opt.value}" data-apt-source="${escapeHtml(sourceKey)}" data-apt-price="${price}" ${disabled ? 'disabled' : ''}${title}>${opt.label}</button>`;
  }).join('');
  const editable = currentStatus === 'pending' || currentStatus === 'confirmed';
  const editBtn = editable
    ? `<button type="button" class="apt-edit-btn" data-apt-id="${appointmentId}"><i class="fas fa-pen"></i> Düzenle</button>`
    : '';
  return `<div class="apt-status-grid"><span class="apt-status-grid-label">Durum değiştir</span><div class="apt-status-grid-btns">${buttons}</div></div>${editBtn}`;
}

const APPT_STATUS_UPDATING_TITLES = {
  completed: 'Randevu Tamamlanıyor',
  cancelled: 'Randevu İptal Ediliyor',
};

function showApptStatusUpdatingOverlay(newStatus) {
  const overlay = $('appt-status-updating-overlay');
  const title = $('appt-status-updating-title');
  if (title) title.textContent = APPT_STATUS_UPDATING_TITLES[newStatus] || 'Durum Güncelleniyor';
  if (overlay) overlay.style.display = 'flex';
}

function hideApptStatusUpdatingOverlay() {
  const overlay = $('appt-status-updating-overlay');
  if (overlay) overlay.style.display = 'none';
}

// afterSuccess verilirse (liste yenileme vb.) bekleme modalı o da bitene kadar açık kalır;
// aksi halde istek bitince modal kapanır ve liste sessizce yüklenirken ekran tepkisiz görünür.
async function updateAppointmentStatus(appointmentId, newStatus, extra, afterSuccess) {
  showApptStatusUpdatingOverlay(newStatus);
  try {
    const body = Object.assign({ status: newStatus }, extra || {});
    const send = () => apiCall(`/admin/appointments/${appointmentId}/status`, {
      method: 'PUT',
      body: JSON.stringify(body),
      timeoutMs: 20000,
      silentNetworkError: true,
    });
    let { ok, data } = await send();
    // Bağlantı koptuysa bir kez tekrar dene: sunucu aynı durumu tekrar
    // uygulamaz (gelir/puan/mesaj ikinci kez oluşmaz), tekrar güvenli.
    if (data?.networkError && navigator.onLine) {
      await new Promise((r) => setTimeout(r, 1500));
      ({ ok, data } = await send());
    }
    if (!ok || !data.success) {
      showToast(
        data?.networkError
          ? 'Bağlantı koptu. İşlem kaydedilmiş olabilir; liste yenilendi, durumu kontrol edin.'
          : (data?.message || 'Durum güncellenemedi'),
        'error'
      );
      // Gerçek durumu göstermek için aktif listeyi tazele.
      if (data?.networkError) {
        try { await reloadActiveAdminAppointments(); } catch { /* yoksay */ }
      }
      return false;
    }
    if (typeof afterSuccess === 'function') {
      const title = $('appt-status-updating-title');
      if (title) title.textContent = 'Liste Güncelleniyor';
      try { await afterSuccess(); } catch (e) { console.error(e); }
    }
    showToast('Durum güncellendi', 'success');
    return true;
  } finally {
    hideApptStatusUpdatingOverlay();
  }
}

// Bir sekmeye geçildiğinde (ya da uygulama arka plandan dönünce) o sekmenin verisini yükler.
// Yetkisi olmayan sekmede uyarı verip panele döner.
async function loadPageData(page) {
  if (page === 'dashboard') await loadDashboard();
  if (page === 'appointments') await loadAppointments();
  if (page === 'pending') await loadPending();
  if (page === 'my-tattoo-requests' || page === 'undecided-requests' || page === 'preconsult-requests') {
    if (!canAccessTattooRequests()) {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
  }
  if (page === 'my-tattoo-requests') await loadMyTattooRequests();
  if (page === 'undecided-requests') await loadUndecidedRequests();
  if (page === 'preconsult-requests') await loadPreconsultRequests();
  if (page === 'all-tattoo-requests') {
    if (getLoggedInStaff()?.role !== 'super_admin') {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
    await loadAllTattooRequests();
  }
  if (page === 'staff') {
    if (!hasStudioAccess()) {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
    await loadStaff();
  }
  if (page === 'schedule') {
    if (!canAccessIncome()) {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
    await loadSchedule();
  }

  // Degraded/disabled sections in tattoo demo build
  if (page === 'reports') {
    if (!canViewIncomeReport()) {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
    // Gelir raporuna girildiğinde her zaman mevcut ay/yılı seç
    const now = new Date();
    const monthSel = $('report-month');
    const yearSel  = $('report-year');
    if (monthSel) monthSel.value = String(now.getMonth() + 1);
    // Liste her açılışta yeniden kurulur: panel yıl dönümünde açık kalsa da yeni yıl görünür
    populateYearSelect(yearSel, now.getFullYear());
    await loadIncomeReport();
  }
  if (page === 'api-settings') await loadWapioSettingsPage();
  if (page === 'message-settings') {
    if (!hasStudioAccess()) {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
    await loadMessageSettings();
  }
  if (page === 'google-calendar') {
    if (!hasStudioAccess()) {
      showToast('Bu sayfaya erişim yetkiniz yok', 'error');
      showSection('dashboard');
      await loadDashboard();
      return;
    }
    await loadGoogleCalendarSettings();
  }
  if (page === 'all-appointments') await loadAllAppointments();
  if (page === 'past-appointments') await loadPastAppointments();
}

// Sidebar "Randevularım" sayaci: bugunden itibaren bekleyen/onayli kendi randevularim.
async function refreshMyAppointmentsBadge() {
  if (!isAdminLoggedInView()) return;
  const { ok, data } = await apiCall(
    `/admin/appointments?start_date=${localIsoDate()}&exclude_completed=true`,
    { method: 'GET' },
  );
  if (!ok || !data?.success) return;
  updateNewRequestsBadge('my-appointments-badge', (data.appointments || []).length);
}

async function reloadActiveAdminAppointments() {
  void refreshMyAppointmentsBadge();
  const active = document.querySelector('.nav-item.active')?.getAttribute('data-page');
  if (active === 'dashboard') await loadDashboard();
  if (active === 'appointments') await loadAppointments();
  if (active === 'pending') await loadPending();
  if (active === 'all-appointments') await loadAllAppointments();
  if (active === 'past-appointments') await loadPastAppointments();
}

// =============================================
// MANUEL RANDEVU
// =============================================

function getLoggedInStaff() {
  try {
    return getAdminStaff();
  } catch {
    return null;
  }
}

function isoDateToTr(iso) {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return `${d}.${m}.${y}`;
}

function getManualApptStaffId() {
  const staff = getLoggedInStaff();
  const group = $('manual-appt-staff-group');
  const sel = $('manual-appt-staff');
  if (hasStudioAccess(staff?.role) && group?.style.display !== 'none' && sel?.value) {
    return parseInt(sel.value, 10);
  }
  return staff?.id != null ? parseInt(staff.id, 10) : null;
}

async function populateManualApptStaffSelect() {
  const staff = getLoggedInStaff();
  const group = $('manual-appt-staff-group');
  const sel = $('manual-appt-staff');
  if (!group || !sel) return;
  if (!hasStudioAccess(staff?.role)) {
    group.style.display = 'none';
    return;
  }
  group.style.display = 'block';
  const { ok, data } = await apiCall('/admin/staff', { method: 'GET' });
  if (!ok || !data.success) return;
  const list = (data.staff || []).filter((s) => isBookableStaffRole(s.role));
  sel.innerHTML = list.map((s) =>
    `<option value="${s.id}">${escapeHtml(s.name || '')}</option>`
  ).join('');
  const preferred = list.find((s) => String(s.id) === String(staff?.id)) || list[0];
  if (preferred) sel.value = String(preferred.id);
}

function localIsoDate(d = new Date()) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

let manualApptDatePicker = null;

function initManualApptDatePicker() {
  const el = $('manual-appt-date');
  if (!el || typeof flatpickr === 'undefined') return;

  if (manualApptDatePicker) {
    manualApptDatePicker.destroy();
    manualApptDatePicker = null;
  }

  manualApptDatePicker = flatpickr(el, {
    locale: 'tr',
    dateFormat: 'Y-m-d',
    altInput: true,
    altFormat: 'd.m.Y',
    disableMobile: true,
    allowInput: false,
    clickOpens: true,
    onChange: () => {
      loadManualAppointmentTimeSlots();
      syncManualApptPastNotice();
    },
  });
}

// Geçmiş tarih/saate açılan randevuda müşteriye "randevunuz oluşturuldu" mesajı
// anlamsız olur: WhatsApp bildirimi otomatik kapatılır (istenirse tekrar açılabilir).
let _manualApptWaAutoOff = false;

function isManualApptInPast() {
  const dateIso = manualApptDatePicker?.selectedDates?.[0]
    ? manualApptDatePicker.formatDate(manualApptDatePicker.selectedDates[0], 'Y-m-d')
    : ($('manual-appt-date')?.value || '');
  const time = $('manual-appt-time')?.value;
  if (!dateIso) return false;
  const [y, mo, d] = dateIso.split('-').map((n) => parseInt(n, 10));
  const [hh, mm] = (time || '23:59').split(':').map((n) => parseInt(n, 10) || 0);
  return new Date(y, mo - 1, d, hh, mm) < new Date();
}

function syncManualApptPastNotice() {
  const chk = $('manual-appt-whatsapp');
  const hint = $('manual-appt-past-hint');
  if (!chk) return;
  if (isManualApptInPast()) {
    if (chk.checked) {
      chk.checked = false;
      _manualApptWaAutoOff = true;
    }
    if (hint) hint.hidden = false;
  } else {
    if (_manualApptWaAutoOff) {
      chk.checked = true;
      _manualApptWaAutoOff = false;
    }
    if (hint) hint.hidden = true;
  }
}

// Üst üste gelen yüklemelerde yalnızca en son isteğin cevabı listeye yazılır.
let _manualApptSlotsSeq = 0;
let _manualApptSlotsKey = '';
let _manualApptDurationTimer = null;

function scheduleManualApptSlotsReload() {
  clearTimeout(_manualApptDurationTimer);
  _manualApptDurationTimer = setTimeout(() => loadManualAppointmentTimeSlots(), 400);
}

async function loadManualAppointmentTimeSlots({ force = false } = {}) {
  clearTimeout(_manualApptDurationTimer);
  const timeSel = $('manual-appt-time');
  const errEl = $('manual-appt-error');
  if (!timeSel) return;
  const prevTime = timeSel.value;

  const dateIso = manualApptDatePicker?.selectedDates?.[0]
    ? manualApptDatePicker.formatDate(manualApptDatePicker.selectedDates[0], 'Y-m-d')
    : ($('manual-appt-date')?.value || '');
  const duration = parseInt($('manual-appt-duration')?.value || '0', 10);
  const staffId = getManualApptStaffId();

  if (!dateIso || !staffId || !duration || duration < 60) {
    _manualApptSlotsSeq += 1;
    _manualApptSlotsKey = '';
    timeSel.innerHTML = '<option value="">Önce tarih ve süre seçin</option>';
    timeSel.disabled = true;
    return;
  }

  // Aynı tarih/sanatçı/süre için liste zaten yüklüyse yeniden yükleme:
  // süre alanından saat listesine geçerken (blur -> change) açılan liste
  // altından değiştirilip seçim silinmesin.
  const key = `${staffId}|${dateIso}|${duration}`;
  if (!force && key === _manualApptSlotsKey && !timeSel.disabled) return;
  _manualApptSlotsKey = key;
  const seq = ++_manualApptSlotsSeq;

  timeSel.disabled = true;
  timeSel.innerHTML = '<option value="">Saatler yükleniyor...</option>';
  if (errEl) errEl.style.display = 'none';

  const dateTr = isoDateToTr(dateIso);
  const qs = new URLSearchParams({
    staff_id: String(staffId),
    date: dateTr,
    duration_minutes: String(duration),
  });

  try {
    const { ok, data } = await apiCall(`/admin/manual-appointment/available-slots?${qs.toString()}`, {
      method: 'GET',
    });
    if (seq !== _manualApptSlotsSeq) return; // daha yeni bir yükleme başladı
    if (!ok || !data.success) {
      _manualApptSlotsKey = '';
      timeSel.innerHTML = '<option value="">Uygun saat bulunamadı</option>';
      return;
    }
    if (data.is_day_closed) {
      timeSel.innerHTML = '<option value="">Bu gün kapalı</option>';
      return;
    }
    const slots = data.available_start_slots || [];
    const busySlots = data.busy_start_slots || [];
    if (!slots.length && !busySlots.length) {
      timeSel.innerHTML = '<option value="">Bu gün için uygun saat yok</option>';
      return;
    }
    timeSel.innerHTML = buildTimeSlotOptionsHtml(slots, busySlots, duration);
    // Önceki seçim hâlâ uygunsa koru.
    if (prevTime && slots.includes(prevTime)) timeSel.value = prevTime;
    timeSel.disabled = false;
    // Korunan saat yeni tarihte geçmişte kalmış olabilir (ör. yarın -> bugün).
    syncManualApptPastNotice();
  } catch (e) {
    if (seq !== _manualApptSlotsSeq) return;
    _manualApptSlotsKey = '';
    console.error(e);
    timeSel.innerHTML = '<option value="">Yükleme hatası</option>';
  }
}

// Talep kartındaki "Randevu Ver" butonundan açılırsa oluşturulan randevu bu talebe bağlanır.
let _manualApptTattooRequestId = null;

function openManualAppointmentModal(prefill = null) {
  const overlay = $('manual-appointment-overlay');
  if (!overlay) return;
  // Butonlara doğrudan listener olarak bağlandığında ilk argüman click event'i olur.
  const pre = prefill && prefill.requestId ? prefill : null;
  _manualApptTattooRequestId = pre ? pre.requestId : null;
  $('manual-appointment-form')?.reset();
  apptPhoneField('manual-appt-phone')?.set('');
  if ($('manual-appt-duration')) $('manual-appt-duration').value = '120';
  if ($('manual-appt-whatsapp')) $('manual-appt-whatsapp').checked = true;
  _manualApptWaAutoOff = false;
  if ($('manual-appt-past-hint')) $('manual-appt-past-hint').hidden = true;
  const errEl = $('manual-appt-error');
  if (errEl) { errEl.textContent = ''; errEl.style.display = 'none'; }
  overlay.style.display = 'flex';
  document.documentElement.classList.add('manual-appt-modal-open');
  document.body.classList.add('manual-appt-modal-open');
  resetManualApptCustomerSuggest();
  initManualApptDatePicker();
  if (manualApptDatePicker) {
    manualApptDatePicker.setDate(localIsoDate(), false);
  } else if ($('manual-appt-date')) {
    $('manual-appt-date').value = localIsoDate();
  }
  populateManualApptStaffSelect().then(() => {
    if (pre?.staffId && $('manual-appt-staff')) {
      const sel = $('manual-appt-staff');
      if (Array.from(sel.options).some((o) => o.value === String(pre.staffId))) {
        sel.value = String(pre.staffId);
      }
    }
    return loadManualAppointmentTimeSlots({ force: true });
  });
  if (pre) {
    apptPhoneField('manual-appt-phone')?.set(pre.phone);
    if ($('manual-appt-name')) $('manual-appt-name').value = pre.name || '';
    if ($('manual-appt-surname')) $('manual-appt-surname').value = pre.surname || '';
    const hint = $('manual-appt-customer-hint');
    if (hint) {
      hint.textContent = `Talep ${pre.referenceNumber || '#' + pre.requestId} için randevu veriliyor.`;
      hint.hidden = false;
    }
    setTimeout(() => $('manual-appt-duration')?.focus(), 80);
  } else {
    setTimeout(() => $('manual-appt-phone')?.focus(), 80);
  }
}

function closeManualAppointmentModal() {
  const overlay = $('manual-appointment-overlay');
  if (overlay) overlay.style.display = 'none';
  document.documentElement.classList.remove('manual-appt-modal-open');
  document.body.classList.remove('manual-appt-modal-open');
  resetManualApptCustomerSuggest();
}

let _manualApptLookupTimer = null;
let _manualApptLookupSeq = 0;
// Öneri listesinden seçilen kayıtlı müşteri (id'si kayıtla birlikte gönderilir).
let _manualApptSelected = null;

function clearManualApptSelection() {
  _manualApptSelected = null;
  if ($('manual-appt-name')) $('manual-appt-name').value = '';
  if ($('manual-appt-surname')) $('manual-appt-surname').value = '';
}

function resetManualApptCustomerSuggest() {
  clearTimeout(_manualApptLookupTimer);
  _manualApptSelected = null;
  const box = $('manual-appt-customer-suggest');
  const hint = $('manual-appt-customer-hint');
  if (box) {
    box.hidden = true;
    box.innerHTML = '';
  }
  if (hint) {
    hint.hidden = true;
    hint.textContent = '';
    hint.classList.remove('is-new', 'is-found');
  }
}

function hideManualApptSuggestList() {
  ['manual-appt-customer-suggest', 'manual-appt-name-suggest'].forEach((id) => {
    const box = $(id);
    if (box) {
      box.hidden = true;
      box.innerHTML = '';
    }
  });
}

function hideManualApptSuggestBox(boxId) {
  const box = $(boxId);
  if (box) {
    box.hidden = true;
    box.innerHTML = '';
  }
}

function applyManualApptCustomer(customer) {
  apptPhoneField('manual-appt-phone')?.set(customer.phone);
  if ($('manual-appt-instagram')) $('manual-appt-instagram').value = customer.instagram ? `@${customer.instagram}` : '';
  if ($('manual-appt-name')) $('manual-appt-name').value = formatPersonName(customer.name || '');
  if ($('manual-appt-surname')) $('manual-appt-surname').value = formatPersonName(customer.surname || '');
  _manualApptSelected = customer;
  hideManualApptSuggestList();
  const hint = $('manual-appt-customer-hint');
  if (hint) {
    const label = (customer.full_name || [customer.name, customer.surname].filter(Boolean).join(' ')).trim();
    hint.hidden = false;
    hint.classList.remove('is-new');
    hint.classList.add('is-found');
    hint.textContent = label
      ? `Kayıtlı müşteri seçildi: ${label}`
      : 'Kayıtlı numara — ad ve soyadı tamamlayın';
  }
  if (customer.name) $('manual-appt-duration')?.focus();
  else $('manual-appt-name')?.focus();
}

function renderManualApptSuggestions(customers, boxId = 'manual-appt-customer-suggest') {
  const box = $(boxId);
  if (!box) return;
  if (!customers.length) {
    hideManualApptSuggestBox(boxId);
    return;
  }
  box.hidden = false;
  box.innerHTML = customers.map((c) => {
    const name = escapeHtml((c.full_name || `${c.name || ''} ${c.surname || ''}`).trim() || 'Ad kayıtlı değil');
    const phone = escapeHtml(customerContactLabel(c));
    return `<button type="button" class="manual-appt-suggest-item" data-customer-id="${Number(c.id)}">
      <span class="manual-appt-suggest-name">${name}</span>
      <span class="manual-appt-suggest-phone">${phone}</span>
    </button>`;
  }).join('');
  box.querySelectorAll('.manual-appt-suggest-item').forEach((btn, idx) => {
    btn.addEventListener('mousedown', (e) => e.preventDefault());
    btn.addEventListener('click', () => applyManualApptCustomer(customers[idx]));
  });
}

async function lookupManualApptCustomers() {
  const hint = $('manual-appt-customer-hint');
  const phone = apptPhoneField('manual-appt-phone').value();
  const digits = phone.key;
  // Seçilen müşterinin numarası değiştirildiyse artık o müşteri değildir. Telefonsuz
  // müşteride seçim korunur: yazılan numara o kayda eklenir.
  const selectedKey = customerPhoneKey(_manualApptSelected?.phone);
  if (selectedKey && digits !== selectedKey) clearManualApptSelection();
  if (phone.national.length < 3) {
    hideManualApptSuggestBox('manual-appt-customer-suggest');
    if (hint && !_manualApptSelected) { hint.hidden = true; hint.textContent = ''; }
    return;
  }
  const seq = ++_manualApptLookupSeq;
  const { ok, data } = await apiCall(`/admin/customers/lookup?q=${encodeURIComponent(digits)}`, { method: 'GET' });
  if (seq !== _manualApptLookupSeq) return;
  if (!ok || !data.success) {
    hideManualApptSuggestBox('manual-appt-customer-suggest');
    return;
  }
  const customers = data.customers || [];
  hideManualApptSuggestBox('manual-appt-name-suggest');
  renderManualApptSuggestions(customers, 'manual-appt-customer-suggest');
  if (!hint) return;
  if (phone.valid && !customers.length && _manualApptSelected && !selectedKey) {
    hint.hidden = false;
    hint.classList.remove('is-new');
    hint.classList.add('is-found');
    hint.textContent = 'Bu numara seçilen müşterinin kaydına eklenecek';
  } else if (phone.valid && !customers.length) {
    hint.hidden = false;
    hint.classList.remove('is-found');
    hint.classList.add('is-new');
    hint.textContent = 'Yeni müşteri — ad ve soyadı girin';
  } else if (customers.length) {
    hint.hidden = false;
    hint.classList.remove('is-new');
    hint.classList.add('is-found');
    hint.textContent = 'Kayıtlı müşteri bulundu — seçmek için tıklayın';
  } else {
    hint.hidden = true;
    hint.textContent = '';
  }
}

async function lookupManualApptByInstagram() {
  const value = ($('manual-appt-instagram')?.value || '').trim();
  const typed = value.replace(/^@/, '').toLowerCase();
  // Yalnızca Instagram adıyla tanınan müşteride ad değiştiyse seçim geçersizdir.
  if (typed && _manualApptSelected?.instagram && !_manualApptSelected.phone
      && typed !== _manualApptSelected.instagram) {
    clearManualApptSelection();
  }
  if (value.replace('@', '').length < 2) {
    hideManualApptSuggestBox('manual-appt-customer-suggest');
    return;
  }
  const seq = ++_manualApptLookupSeq;
  const { ok, data } = await apiCall(`/admin/customers/lookup?by=instagram&q=${encodeURIComponent(value)}`, { method: 'GET' });
  if (seq !== _manualApptLookupSeq) return;
  if (!ok || !data.success) return;
  renderManualApptSuggestions(data.customers || [], 'manual-appt-customer-suggest');
}

function scheduleManualApptCustomerLookup() {
  clearTimeout(_manualApptLookupTimer);
  _manualApptLookupTimer = setTimeout(() => {
    lookupManualApptCustomers().catch(() => {});
  }, 220);
}

async function lookupManualApptCustomersByName(openList = false) {
  const nameEl = $('manual-appt-name');
  const q = (nameEl?.value || '').trim();
  hideManualApptSuggestBox('manual-appt-customer-suggest');
  const seq = ++_manualApptLookupSeq;
  const params = new URLSearchParams({ by: 'name' });
  if (q) params.set('q', q);
  const { ok, data } = await apiCall(`/admin/customers/lookup?${params.toString()}`, { method: 'GET' });
  if (seq !== _manualApptLookupSeq) return;
  if (!ok || !data.success) {
    hideManualApptSuggestBox('manual-appt-name-suggest');
    return;
  }
  const customers = data.customers || [];
  if (!customers.length && !openList && !q) {
    hideManualApptSuggestBox('manual-appt-name-suggest');
    return;
  }
  renderManualApptSuggestions(customers, 'manual-appt-name-suggest');
}

function scheduleManualApptNameLookup(openList = false) {
  clearTimeout(_manualApptLookupTimer);
  _manualApptLookupTimer = setTimeout(() => {
    lookupManualApptCustomersByName(openList).catch(() => {});
  }, openList ? 0 : 180);
}

// Manuel randevu gönderimi: 25 sn süre sınırı + bağlantı hatasında bir kez
// tekrar. Tekrar güvenli: aynı sanatçıya çakışan randevuyu veritabanı reddeder.
async function postManualAppointment(body) {
  const send = () => apiCall('/admin/appointments/manual', {
    method: 'POST',
    body: JSON.stringify(body),
    timeoutMs: 25000,
    silentNetworkError: true,
  });
  let result = await send();
  if (result.data?.networkError) {
    await new Promise((r) => setTimeout(r, 1500));
    const retry = await send();
    if (retry.status === 409 && !retry.data?.code) {
      // İlk istek aslında ulaşmış ve randevu oluşmuş olabilir.
      retry.data = {
        ...retry.data,
        message: 'Bağlantı koptu. Randevu oluşmuş olabilir; lütfen randevu listesini kontrol edin.',
      };
    }
    result = retry;
  }
  if (result.data?.networkError && !result.data?.message?.startsWith('Sunucu yanıtı')) {
    result.data.message = 'Sunucuya ulaşılamadı (bağlantı koptu veya zaman aşımı). Önce randevu listesini kontrol edin, randevu yoksa tekrar deneyin.';
  }
  return result;
}

async function submitManualAppointment(e) {
  e.preventDefault();
  const errEl = $('manual-appt-error');
  const phoneField = apptPhoneField('manual-appt-phone');
  const phoneValue = phoneField.value();
  const phone = phoneValue.valid ? phoneValue.value : '';
  const instagram = ($('manual-appt-instagram')?.value || '').trim();
  const name = formatPersonName($('manual-appt-name')?.value || '');
  const surname = formatPersonName($('manual-appt-surname')?.value || '');
  const dateIso = manualApptDatePicker?.selectedDates?.[0]
    ? manualApptDatePicker.formatDate(manualApptDatePicker.selectedDates[0], 'Y-m-d')
    : ($('manual-appt-date')?.value || '');
  const time = $('manual-appt-time')?.value;
  const duration = parseInt($('manual-appt-duration')?.value || '0', 10);
  const price = parsePriceInput($('manual-appt-price')?.value);
  const sendWhatsapp = $('manual-appt-whatsapp')?.checked !== false;
  const staffId = getManualApptStaffId();

  if (!phoneValue.empty && !phone) {
    if (errEl) { errEl.textContent = phoneField.errorMessage(); errEl.style.display = 'block'; }
    return;
  }
  if (!phone && !instagram) {
    if (errEl) { errEl.textContent = 'Telefon veya Instagram kullanıcı adı girin'; errEl.style.display = 'block'; }
    return;
  }
  if (!name || !surname) {
    if (errEl) { errEl.textContent = 'Ad ve soyad zorunludur'; errEl.style.display = 'block'; }
    return;
  }
  if (!dateIso || !time) {
    if (errEl) { errEl.textContent = 'Tarih ve saat seçin'; errEl.style.display = 'block'; }
    return;
  }
  if (!duration || duration < 60 || duration % 60 !== 0) {
    if (errEl) { errEl.textContent = 'Süre 60\'ın katı olmalı'; errEl.style.display = 'block'; }
    return;
  }
  if (!(price > 0)) {
    if (errEl) {
      errEl.textContent = price === null ? 'Ücret girin (gelir raporu için zorunlu)' : 'Geçerli bir ücret girin (ör. 1.500)';
      errEl.style.display = 'block';
    }
    return;
  }

  const btn = $('submit-manual-appointment-btn');
  if (btn) btn.disabled = true;
  if (errEl) errEl.style.display = 'none';

  // Saat uygunluğu burada ayrıca sorgulanmaz: backend kayıt anında kilitli
  // kontrol yapar ve doluysa 409 döner. Ek istek mobilde sessiz bekleme yaratıyordu.
  const body = {
    name,
    surname,
    date: isoDateToTr(dateIso),
    time,
    duration_minutes: duration,
    price,
    send_whatsapp: sendWhatsapp,
  };
  if (phone) body.phone = phone;
  if (instagram) body.instagram = instagram;
  if (staffId) body.staff_id = staffId;
  const selectedCustomer = _manualApptSelected;
  if (selectedCustomer?.id) body.customer_id = selectedCustomer.id;
  const linkedRequestId = _manualApptTattooRequestId;
  if (linkedRequestId) body.tattoo_request_id = linkedRequestId;

  closeManualAppointmentModal();
  const creatingOverlay = $('manual-appt-creating-overlay');
  if (creatingOverlay) creatingOverlay.style.display = 'flex';

  let ok, data, status;
  try {
    ({ ok, data, status } = await postManualAppointment(body));
    // Bilgiler kayıttakinden farklıysa: personele sor, sonra tekrar gönder.
    while (!ok && ((data?.code === 'name_mismatch' && body.update_name === undefined)
        || (data?.code === 'instagram_mismatch' && body.update_instagram === undefined))) {
      if (creatingOverlay) creatingOverlay.style.display = 'none';
      if (data.code === 'name_mismatch') {
        const oldFull = `${data.existing_name || ''} ${data.existing_surname || ''}`.trim();
        const contact = formatPhoneDisplay(phone) || (instagram ? `@${instagram.replace(/^@/, '')}` : '');
        const choice = await askNameMismatch(contact, oldFull, `${name} ${surname}`.trim());
        if (choice === null) {
          data = { success: false, message: 'Telefon / Instagram bilgisini kontrol edin.' };
          break;
        }
        body.update_name = choice;
      } else {
        body.update_instagram = await customConfirm(
          'Instagram adı farklı',
          `Bu müşteri @${data.existing_instagram} olarak kayıtlı, formda @${instagram.replace(/^@/, '')} yazıyor. `
          + 'Onayla: kayıt güncellenir. Vazgeç: kayıtlı Instagram adı korunur. Randevu iki durumda da oluşturulur.',
        );
      }
      if (creatingOverlay) creatingOverlay.style.display = 'flex';
      ({ ok, data, status } = await postManualAppointment(body));
    }
  } finally {
    if (creatingOverlay) creatingOverlay.style.display = 'none';
    if (btn) btn.disabled = false;
  }

  if (!ok || !data.success) {
    // Basarisizsa formu tekrar ac, girilen bilgiler kaybolmasin.
    $('manual-appointment-overlay') && ($('manual-appointment-overlay').style.display = 'flex');
    _manualApptSelected = selectedCustomer; // modal kapanırken sıfırlanmıştı
    if (errEl) {
      errEl.textContent = data?.message || 'Randevu oluşturulamadı';
      errEl.style.display = 'block';
    }
    // Saat dolu / gün kapalı: güncel listeyi getir (seçim hâlâ uygunsa korunur).
    if (data?.code !== 'name_mismatch' && (status === 409 || status === 400)) {
      loadManualAppointmentTimeSlots({ force: true });
    }
    return;
  }

  const detailEl = $('manual-appt-success-detail');
  if (detailEl) {
    const disc = data.loyalty_discount;
    const savedName = `${data.customer?.name || name} ${data.customer?.surname || surname}`.trim();
    detailEl.textContent = `${savedName} — ${isoDateToTr(dateIso)} ${time}` + (disc
      ? ` · %${disc.percent} sadakat indirimi (${disc.code}): ${disc.original_price} ₺ → ${disc.final_price} ₺`
      : '') + (data.request_link_warning ? `\n⚠️ ${data.request_link_warning}` : '');
    detailEl.style.whiteSpace = 'pre-line';
  }
  const successOverlay = $('manual-appt-success-overlay');
  if (successOverlay) successOverlay.style.display = 'flex';

  await reloadActiveAdminAppointments();
  // Talep randevuya dönüştü (manuel ya da otomatik eşleşme) — talep listelerini yenile
  await reloadNewTattooRequestPages();
}

// =============================================
// RANDEVU DÜZENLEME
// =============================================
let editApptDatePicker = null;
let _editApptOriginalStaffId = null;
// Google'dan gelen 45/90 dk gibi süreler: değiştirilmediği sürece kaydedilebilir.
let _editApptOriginalDuration = null;

function getEditApptStaffId() {
  const staff = getLoggedInStaff();
  const group = $('edit-appt-staff-group');
  const sel = $('edit-appt-staff');
  if (hasStudioAccess(staff?.role) && group?.style.display !== 'none' && sel?.value) {
    return parseInt(sel.value, 10);
  }
  return _editApptOriginalStaffId;
}

async function populateEditApptStaffSelect(currentStaffId) {
  const staff = getLoggedInStaff();
  const group = $('edit-appt-staff-group');
  const sel = $('edit-appt-staff');
  if (!group || !sel) return;
  if (!hasStudioAccess(staff?.role)) {
    group.style.display = 'none';
    return;
  }
  group.style.display = 'block';
  const { ok, data } = await apiCall('/admin/staff', { method: 'GET' });
  if (!ok || !data.success) return;
  const list = (data.staff || []).filter((s) => isBookableStaffRole(s.role));
  sel.innerHTML = list.map((s) =>
    `<option value="${s.id}">${escapeHtml(s.name || '')}</option>`
  ).join('');
  const preferred = list.find((s) => String(s.id) === String(currentStaffId)) || list[0];
  if (preferred) sel.value = String(preferred.id);
}

function initEditApptDatePicker() {
  const el = $('edit-appt-date');
  if (!el || typeof flatpickr === 'undefined') return;
  if (editApptDatePicker) {
    editApptDatePicker.destroy();
    editApptDatePicker = null;
  }
  editApptDatePicker = flatpickr(el, {
    locale: 'tr',
    dateFormat: 'Y-m-d',
    altInput: true,
    altFormat: 'd.m.Y',
    disableMobile: true,
    allowInput: false,
    clickOpens: true,
    onChange: () => loadEditApptTimeSlots(),
  });
}

function slotEndLabel(startTime, durationMinutes) {
  const [h, m] = String(startTime || '').split(':').map((n) => parseInt(n, 10) || 0);
  const dur = parseInt(durationMinutes, 10) || 0;
  let total = ((h * 60 + m + dur) % 1440 + 1440) % 1440;
  const eh = String(Math.floor(total / 60)).padStart(2, '0');
  const em = String(total % 60).padStart(2, '0');
  return `${eh}:${em}`;
}

/**
 * Saat seçimi <option> listesi: seçilebilir saatler "12:00 - 13:00" aralığıyla,
 * dolu olanlar kırmızı ve seçilemez şekilde ("dolu") listelenir.
 */
function buildTimeSlotOptionsHtml(availableSlots, busySlots, durationMinutes) {
  const rows = [
    ...availableSlots.map((t) => ({ t, busy: false })),
    ...busySlots.map((t) => ({ t, busy: true })),
  ].sort((a, b) => a.t.localeCompare(b.t));
  const placeholder = availableSlots.length ? 'Saat seçin' : 'Bu gün için uygun saat yok';
  return `<option value="">${placeholder}</option>` + rows.map(({ t, busy }) => {
    const label = `${t} - ${slotEndLabel(t, durationMinutes)}`;
    return busy
      ? `<option value="${t}" class="slot-busy" disabled>${label} · dolu</option>`
      : `<option value="${t}">${label}</option>`;
  }).join('');
}

async function loadEditApptTimeSlots(preserveTime) {
  const timeSel = $('edit-appt-time');
  const errEl = $('edit-appt-error');
  if (!timeSel) return;

  const dateIso = editApptDatePicker?.selectedDates?.[0]
    ? editApptDatePicker.formatDate(editApptDatePicker.selectedDates[0], 'Y-m-d')
    : ($('edit-appt-date')?.value || '');
  const duration = parseInt($('edit-appt-duration')?.value || '0', 10);
  const staffId = getEditApptStaffId();
  const apptId = $('edit-appt-id')?.value;

  if (!dateIso || !staffId || !duration || duration < 1) {
    timeSel.innerHTML = '<option value="">Önce tarih ve süre seçin</option>';
    timeSel.disabled = true;
    return;
  }

  timeSel.disabled = true;
  timeSel.innerHTML = '<option value="">Saatler yükleniyor...</option>';
  if (errEl) errEl.style.display = 'none';

  const dateTr = isoDateToTr(dateIso);
  const qs = new URLSearchParams({
    staff_id: String(staffId),
    date: dateTr,
    duration_minutes: String(duration),
    exclude_appointment_id: String(apptId || ''),
  });

  try {
    const { ok, data } = await apiCall(`/admin/manual-appointment/available-slots?${qs.toString()}`, {
      method: 'GET',
    });
    if (!ok || !data.success) {
      timeSel.innerHTML = '<option value="">Uygun saat bulunamadı</option>';
      return;
    }
    if (data.is_day_closed) {
      timeSel.innerHTML = '<option value="">Bu gün kapalı</option>';
      return;
    }
    const slots = data.available_start_slots || [];
    const busySlots = data.busy_start_slots || [];
    if (!slots.length && !busySlots.length) {
      timeSel.innerHTML = '<option value="">Bu gün için uygun saat yok</option>';
      return;
    }
    timeSel.innerHTML = buildTimeSlotOptionsHtml(slots, busySlots, duration);
    // Google'dan gelen 12:20 gibi saat başına denk gelmeyen mevcut saat listede yoktur;
    // seçili kalabilmesi için "mevcut" olarak eklenir.
    if (preserveTime && !slots.includes(preserveTime) && !busySlots.includes(preserveTime)
        && !preserveTime.endsWith(':00')) {
      const cur = document.createElement('option');
      cur.value = preserveTime;
      cur.textContent = `${preserveTime} - ${slotEndLabel(preserveTime, duration)} (mevcut)`;
      timeSel.insertBefore(cur, timeSel.options[1] || null);
    }
    timeSel.disabled = false;
    if (preserveTime && Array.from(timeSel.options).some((o) => o.value === preserveTime && !o.disabled)) {
      timeSel.value = preserveTime;
    }
  } catch (e) {
    console.error(e);
    timeSel.innerHTML = '<option value="">Yükleme hatası</option>';
  }
}

function openEditAppointmentModal(appointment) {
  const overlay = $('edit-appointment-overlay');
  if (!overlay || !appointment) return;
  $('edit-appointment-form')?.reset();
  const errEl = $('edit-appt-error');
  if (errEl) { errEl.textContent = ''; errEl.style.display = 'none'; }

  _editApptOriginalStaffId = appointment.staff?.id != null ? parseInt(appointment.staff.id, 10) : null;
  if ($('edit-appt-id')) $('edit-appt-id').value = appointment.id;
  apptPhoneField('edit-appt-phone')?.set(appointment.customer?.phone);
  if ($('edit-appt-instagram')) $('edit-appt-instagram').value = appointment.customer?.instagram ? `@${appointment.customer.instagram}` : '';
  if ($('edit-appt-name')) $('edit-appt-name').value = formatPersonName(appointment.customer?.name || '');
  if ($('edit-appt-surname')) $('edit-appt-surname').value = formatPersonName(appointment.customer?.surname || '');
  _editApptOriginalDuration = parseInt(appointment.duration_minutes, 10) || 60;
  const durInput = $('edit-appt-duration');
  if (durInput) {
    // Yeni süre 60'ın katı olmalı; mevcut süre 60'ın katı değilse alan ona göre esner.
    const hourly = _editApptOriginalDuration % 60 === 0;
    durInput.min = hourly ? '60' : '1';
    durInput.step = hourly ? '60' : '1';
    durInput.value = _editApptOriginalDuration;
  }
  if ($('edit-appt-price')) $('edit-appt-price').value = formatPriceInput(appointment.price);

  overlay.style.display = 'flex';
  document.documentElement.classList.add('manual-appt-modal-open');
  document.body.classList.add('manual-appt-modal-open');

  const [d, m, y] = (appointment.date || '').split('.');
  const dateIso = (d && m && y) ? `${y}-${m}-${d}` : localIsoDate();

  initEditApptDatePicker();
  if (editApptDatePicker) {
    editApptDatePicker.setDate(dateIso, false);
  } else if ($('edit-appt-date')) {
    $('edit-appt-date').value = dateIso;
  }

  populateEditApptStaffSelect(_editApptOriginalStaffId).then(() => {
    loadEditApptTimeSlots(appointment.time);
  });
}

function closeEditAppointmentModal() {
  const overlay = $('edit-appointment-overlay');
  if (overlay) overlay.style.display = 'none';
  document.documentElement.classList.remove('manual-appt-modal-open');
  document.body.classList.remove('manual-appt-modal-open');
}

async function submitEditAppointment(e) {
  e.preventDefault();
  const errEl = $('edit-appt-error');
  const apptId = $('edit-appt-id')?.value;
  const phoneField = apptPhoneField('edit-appt-phone');
  const phoneValue = phoneField.value();
  const phone = phoneValue.valid ? phoneValue.value : '';
  const instagram = ($('edit-appt-instagram')?.value || '').trim();
  const name = formatPersonName($('edit-appt-name')?.value || '');
  const surname = formatPersonName($('edit-appt-surname')?.value || '');
  const dateIso = editApptDatePicker?.selectedDates?.[0]
    ? editApptDatePicker.formatDate(editApptDatePicker.selectedDates[0], 'Y-m-d')
    : ($('edit-appt-date')?.value || '');
  const time = $('edit-appt-time')?.value;
  const duration = parseInt($('edit-appt-duration')?.value || '0', 10);
  const price = parsePriceInput($('edit-appt-price')?.value) ?? 0;
  const staffId = getEditApptStaffId();

  if (!apptId) return;
  if (!phoneValue.empty && !phone) {
    if (errEl) { errEl.textContent = phoneField.errorMessage(); errEl.style.display = 'block'; }
    return;
  }
  if (!phone && !instagram) {
    if (errEl) { errEl.textContent = 'Telefon veya Instagram kullanıcı adı girin'; errEl.style.display = 'block'; }
    return;
  }
  if (!name || !surname) {
    if (errEl) { errEl.textContent = 'Ad ve soyad zorunludur'; errEl.style.display = 'block'; }
    return;
  }
  if (!dateIso || !time) {
    if (errEl) { errEl.textContent = 'Tarih ve saat seçin'; errEl.style.display = 'block'; }
    return;
  }
  if (!duration || (duration !== _editApptOriginalDuration && (duration < 60 || duration % 60 !== 0))) {
    if (errEl) { errEl.textContent = 'Süre 60\'ın katı olmalı'; errEl.style.display = 'block'; }
    return;
  }
  if (Number.isNaN(price)) {
    if (errEl) { errEl.textContent = 'Geçerli bir ücret girin (ör. 1.500)'; errEl.style.display = 'block'; }
    return;
  }

  const btn = $('submit-edit-appointment-btn');
  if (btn) btn.disabled = true;
  if (errEl) errEl.style.display = 'none';

  const body = {
    name,
    surname,
    instagram,
    date: isoDateToTr(dateIso),
    time,
    duration_minutes: duration,
    price,
  };
  if (phone) body.phone = phone;
  if (staffId) body.staff_id = staffId;

  closeEditAppointmentModal();
  const savingOverlay = $('edit-appt-saving-overlay');
  if (savingOverlay) savingOverlay.style.display = 'flex';

  let ok, data;
  try {
    ({ ok, data } = await apiCall(`/admin/appointments/${apptId}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }));
  } finally {
    if (savingOverlay) savingOverlay.style.display = 'none';
    if (btn) btn.disabled = false;
  }

  if (!ok || !data.success) {
    $('edit-appointment-overlay') && ($('edit-appointment-overlay').style.display = 'flex');
    if (errEl) {
      errEl.textContent = data?.message || 'Randevu güncellenemedi';
      errEl.style.display = 'block';
    }
    return;
  }

  showToast('Randevu güncellendi', 'success');
  await reloadActiveAdminAppointments();
}

function googleAppointmentNeedsPrice(appointment) {
  if (!appointment) return false;
  if (appointmentSourceKey(appointment.source) !== 'google') return false;
  if (parseFloat(appointment.price || 0) > 0) return false;
  const status = appointment.status;
  return status !== 'completed' && status !== 'cancelled';
}

function googlePriceHintRow(appointment) {
  if (!googleAppointmentNeedsPrice(appointment)) return '';
  return `<div class="apt-detail-row">
             <span class="apt-detail-icon"><i class="fas fa-tag"></i></span>
             <span class="apt-detail-label">Fiyat:</span>
             <span class="apt-detail-value" style="color:var(--text-muted);">Tamamlamak için ücret girin</span>
           </div>`;
}

let _gcalCompleteCtx = null;

function closeGoogleCompletePriceModal() {
  _gcalCompleteCtx = null;
  const overlay = $('gcal-complete-price-overlay');
  if (overlay) overlay.style.display = 'none';
  const errEl = $('gcal-complete-price-error');
  if (errEl) { errEl.textContent = ''; errEl.style.display = 'none'; }
}

function openGoogleCompletePriceModal(appointmentId, afterSuccess) {
  _gcalCompleteCtx = { appointmentId, afterSuccess };
  const overlay = $('gcal-complete-price-overlay');
  const input = $('gcal-complete-price');
  const errEl = $('gcal-complete-price-error');
  if (errEl) { errEl.textContent = ''; errEl.style.display = 'none'; }
  if (input) input.value = '';
  if (overlay) overlay.style.display = 'flex';
  setTimeout(() => input && input.focus(), 50);
}

async function submitGoogleCompletePrice() {
  const ctx = _gcalCompleteCtx;
  const errEl = $('gcal-complete-price-error');
  if (!ctx || !ctx.appointmentId) return;
  const price = parseFloat($('gcal-complete-price')?.value || '0');
  if (!(price > 0) || Number.isNaN(price)) {
    if (errEl) {
      errEl.textContent = 'Tamamlamak için 0’dan büyük bir ücret girin';
      errEl.style.display = 'block';
    }
    return;
  }
  const btn = $('gcal-complete-price-submit');
  if (btn) btn.disabled = true;
  const afterSuccess = ctx.afterSuccess;
  const ok = await updateAppointmentStatus(ctx.appointmentId, 'completed', { price }, async () => {
    closeGoogleCompletePriceModal();
    if (typeof afterSuccess === 'function') await afterSuccess();
    else await reloadActiveAdminAppointments();
  });
  if (btn) btn.disabled = false;
  if (!ok) return;
}

function bindAppointmentStatusControls(container, afterSuccess) {
  container.querySelectorAll('.apt-status-btn[data-status-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (btn.disabled || btn.classList.contains('is-current')) return;
      const id = btn.getAttribute('data-status-id');
      const status = btn.getAttribute('data-status-val');
      const source = btn.getAttribute('data-apt-source') || '';
      const price = parseFloat(btn.getAttribute('data-apt-price') || '0') || 0;
      if (status === 'completed' && appointmentSourceKey(source) === 'google' && price <= 0) {
        openGoogleCompletePriceModal(id, afterSuccess);
        return;
      }
      if (status === 'cancelled') {
        const confirmed = await customConfirm(
          'Emin misiniz?',
          `Bu randevuyu iptal etmek istediğinizden emin misiniz? Yanlışlıkla dokunulan bir durum düğmesi randevuyu geri alınamaz şekilde değiştirir.`,
        );
        if (!confirmed) return;
      }
      btn.disabled = true;
      await updateAppointmentStatus(id, status, null, async () => {
        if (typeof afterSuccess === 'function') await afterSuccess();
        else await reloadActiveAdminAppointments();
      });
      btn.disabled = false;
    });
  });
  container.querySelectorAll('.apt-edit-btn[data-apt-id]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-apt-id');
      const appointment = _apptDataById[id];
      if (appointment) openEditAppointmentModal(appointment);
    });
  });
}

function renderDisabled(sectionId, title, message) {
  const sec = $(sectionId);
  if (!sec) return;
  const container = sec.querySelector('.services-list, .appointments-list, .time-off-container, .all-appointments-container') || sec;
  container.innerHTML = `
    <div style="padding:16px; border:1px dashed rgba(0,0,0,.2); border-radius:12px;">
      <div style="font-weight:400; margin-bottom:8px;">${escapeHtml(title)}</div>
      <div style="color: var(--text-secondary); line-height:1.5;">${escapeHtml(message)}</div>
    </div>
  `;
}

function wapioCompatStatusIcon(status) {
  if (status === 'ok') return '✅';
  if (status === 'warn') return '⚠️';
  return '❌';
}

function renderWapioCompatReport(report) {
  const el = $('wapio-compat-results');
  if (!el || !report) return;
  const checks = report.checks || [];
  const rows = checks.map((c) => {
    const details = c.details || {};
    const detailLines = [];
    if (details.http_status != null) detailLines.push(`HTTP ${details.http_status}`);
    if (details.session_state) detailLines.push(`Oturum: ${details.session_state}`);
    if (details.endpoint_exists === false) detailLines.push('Endpoint bulunamadı (404) — API değişmiş olabilir');
    if (details.missing?.length) detailLines.push(`Eksik: ${details.missing.join(', ')}`);
    if (details.note) detailLines.push(details.note);
    if (details.error) detailLines.push(String(details.error));
    return `<div class="wapio-compat-row wapio-compat-row--${escapeHtml(c.status || 'fail')}">
      <div class="wapio-compat-row-head">${wapioCompatStatusIcon(c.status)} <strong>${escapeHtml(c.label || c.id)}</strong></div>
      ${detailLines.length ? `<div class="wapio-compat-row-detail">${detailLines.map((d) => escapeHtml(d)).join(' · ')}</div>` : ''}
    </div>`;
  }).join('');
  el.innerHTML = `
    <div class="wapio-compat-summary wapio-compat-summary--${report.compatible ? 'ok' : 'fail'}">
      ${report.compatible ? '✅ Kritik endpoint\'ler uyumlu görünüyor' : '❌ Uyumsuzluk tespit edildi — Wapio dokümanını kontrol edin'}
    </div>
    <div class="wapio-compat-meta">Kontrol: ${escapeHtml(report.checked_at || '—')} · Sözleşme: ${escapeHtml(report.contract_version || '—')}</div>
    ${report.webhook_url ? `<div class="wapio-compat-meta">Webhook: <code>${escapeHtml(report.webhook_url)}</code></div>` : ''}
    ${rows}
    ${report.action_required ? `<p class="wapio-compat-action">${escapeHtml(report.action_required)}</p>` : ''}
  `;
  el.hidden = false;
}

let whatsAppProvider = 'evolution'; // Wapio devre dışı — yalnızca Evolution

function whatsAppAdminPaths() {
  // if (whatsAppProvider === 'wapio') { ... Wapio uçları devre dışı }
  return {
    settings: '/admin/evolution-settings',
    status: '/admin/evolution/session-status',
    create: '/admin/evolution/create-instance',
    qr: '/admin/evolution/connect',
    webhook: '/admin/evolution/update-webhook',
  };
}

async function applyWhatsAppProviderUi() {
  const hint = $('whatsapp-provider-hint');
  const advanced = $('wapio-advanced-panel');
  const urlGroup = $('whatsapp-api-url-group');
  whatsAppProvider = 'evolution';
  try {
    const res = await apiCall('/admin/whatsapp/provider');
    if (res.data?.provider === 'evolution') {
      whatsAppProvider = 'evolution';
    }
  } catch (_) {
    /* backend yanıt vermezse Evolution varsayılan */
  }

  if (hint) hint.textContent = 'Sağlayıcı: Evolution API (self-hosted)';
  if (advanced) advanced.hidden = true;
  if (urlGroup) urlGroup.style.display = '';

  const labelKey = $('label-wapio-api-key');
  const labelSession = $('label-wapio-session-id');
  const labelDevice = $('label-wapio-device-name');
  const createBtn = $('wapio-create-device-btn');
  if (labelKey) labelKey.textContent = 'Evolution API Key (apikey header)';
  if (labelSession) labelSession.textContent = 'Instance name';
  if (labelDevice) labelDevice.textContent = 'Yeni instance adı';
  if (createBtn) createBtn.innerHTML = '<i class="fas fa-plus"></i> Instance Oluştur';
}

async function loadWapioSettingsPage() {
  const versionEl = $('wapio-contract-version');
  const resultsEl = $('wapio-compat-results');
  if (resultsEl) resultsEl.hidden = true;

  await applyWhatsAppProviderUi();

  if (versionEl) versionEl.textContent = 'Evolution API v2';
  // Wapio sözleşme/compat devre dışı

  const paths = whatsAppAdminPaths();
  const settingsRes = await apiCall(paths.settings);
  if (settingsRes.ok && settingsRes.data?.settings) {
    const s = settingsRes.data.settings;
    if ($('wapio-api-key')) $('wapio-api-key').value = s.api_key || s.api_token || '';
    if ($('wapio-session-id')) {
      $('wapio-session-id').value = s.session_id || s.instance_id || s.instance_name || '';
    }
    if ($('wapio-device-name')) {
      $('wapio-device-name').value = s.device_name || s.instance_name || 'roof-tattoo';
    }
    if ($('whatsapp-api-url') && s.api_url) $('whatsapp-api-url').value = s.api_url;
    syncWelcomeEnabledToggles(s.welcome_message_enabled !== false);
    if ($('wapio-otp-keyboard-enabled')) {
      $('wapio-otp-keyboard-enabled').checked = s.otp_keyboard_hint_enabled !== false;
    }
  }

  await refreshWapioConnectionStatus({ silent: true });
  // Sayfa acildiginda bir kez kontrol yeterli degil — admin paneli acik
  // birakilirsa rozet donuk kalip arka planda baglanti koptugunde bile
  // "basarili" gostermeye devam ediyordu. Sayfadan ayrilinca (bkz. yukarida
  // "page !== 'api-settings'" temizligi) zaten durduruluyor.
  startWapioStatusPolling({ intervalMs: 20000 });

  const sessionId = ($('wapio-session-id')?.value || '').trim();
  if (sessionId) startWapioStatusPolling({ intervalMs: 5000 });
}

let wapioStatusPollTimer = null;
let whatsAppStatusStickyUntil = 0;

function renderWapioConnectionStatus(connection) {
  const badge = $('wapio-connection-status');
  if (!badge) return;

  const labelEl = badge.querySelector('.wapio-connection-status-label');
  let state = connection?.state || 'unknown';
  let label = connection?.label || 'Başarısız';
  let detail = connection?.detail || '';

  if (connection?.connected) {
    whatsAppStatusStickyUntil = Date.now() + 45000;
  } else if (
    state === 'pending' &&
    whatsAppStatusStickyUntil > Date.now() &&
    (connection?.raw_state === 'connecting' || (detail && detail.includes('yenileniyor')))
  ) {
    state = 'connected';
    label = 'Başarılı';
    detail = 'WhatsApp bağlı (kısa süreli yenileme)';
  }

  badge.className = `wapio-connection-status wapio-connection-status--${state}`;
  if (labelEl) {
    labelEl.textContent = state === 'connected' ? label : (detail ? `${label} — ${detail}` : label);
  }
}

function stopWapioStatusPolling() {
  if (wapioStatusPollTimer) {
    clearInterval(wapioStatusPollTimer);
    wapioStatusPollTimer = null;
  }
}

function startWapioStatusPolling({ intervalMs = 5000, stopWhenConnected = false } = {}) {
  stopWapioStatusPolling();
  wapioStatusPollTimer = setInterval(async () => {
    const connected = await refreshWapioConnectionStatus({ silent: true, fromPoll: true });
    if (stopWhenConnected && connected) {
      stopWapioStatusPolling();
      startWapioStatusPolling({ intervalMs: 5000, stopWhenConnected: false });
    }
  }, intervalMs);
}

async function refreshWapioConnectionStatus({ silent = false, fromPoll = false } = {}) {
  const badge = $('wapio-connection-status');
  if (badge && !fromPoll) {
    badge.className = 'wapio-connection-status wapio-connection-status--checking';
    const labelEl = badge.querySelector('.wapio-connection-status-label');
    if (labelEl) labelEl.textContent = 'Kontrol ediliyor…';
  }

  const res = await apiCall(whatsAppAdminPaths().status);
  if (res.ok && res.data?.connection) {
    renderWapioConnectionStatus(res.data.connection);
    if (!silent) {
      const ok = res.data.connection.connected;
      showToast(
        ok ? 'WhatsApp bağlantısı aktif' : (res.data.connection.detail || 'Bağlantı yok'),
        ok ? 'success' : 'error',
      );
    }
    return !!res.data.connection.connected;
  }

  renderWapioConnectionStatus({
    state: 'error',
    label: 'Başarısız',
    detail: res.data?.message || 'Durum alınamadı',
  });
  if (!silent) showToast('Bağlantı durumu alınamadı', 'error');
  return false;
}

async function saveWapioSettings({ silent = false, reload = true } = {}) {
  const apiKey = ($('wapio-api-key')?.value || '').trim();
  const sessionId = ($('wapio-session-id')?.value || '').trim();
  const deviceName = ($('wapio-device-name')?.value || 'roof-tattoo').trim();
  const welcomeEnabled = !!$('wapio-welcome-enabled')?.checked;
  const otpKeyboardEnabled = !!$('wapio-otp-keyboard-enabled')?.checked;
  const apiUrl = ($('whatsapp-api-url')?.value || '').trim();
  if (!apiKey) {
    if (!silent) showToast('API Key zorunludur', 'error');
    return false;
  }
  const body =
    whatsAppProvider === 'wapio'
      ? {
          api_key: apiKey,
          session_id: sessionId,
          device_name: deviceName,
          welcome_message_enabled: welcomeEnabled,
        }
      : {
          api_key: apiKey,
          instance_name: sessionId || deviceName,
          api_url: apiUrl || undefined,
          welcome_message_enabled: welcomeEnabled,
          otp_keyboard_hint_enabled: otpKeyboardEnabled,
        };
  const res = await apiCall(whatsAppAdminPaths().settings, {
    method: 'PUT',
    body: JSON.stringify(body),
  });
  if (res.ok) {
    if (!silent) showToast(res.data?.message || 'Kaydedildi', 'success');
    if (reload) await loadWapioSettingsPage();
    return true;
  }
  if (!silent) showToast(res.data?.message || 'Kaydedilemedi', 'error');
  return false;
}

function showWapioQrImage(qrImage) {
  const wrap = $('wapio-qr-wrap');
  const img = $('wapio-qr-image');
  if (!wrap || !img || !qrImage) return;
  const src = qrImage.startsWith('data:') ? qrImage : `data:image/png;base64,${qrImage}`;
  img.src = src;
  wrap.hidden = false;
}

async function wapioCreateDevice() {
  const deviceName = ($('wapio-device-name')?.value || 'roof-tattoo').trim();
  const payload =
    whatsAppProvider === 'wapio'
      ? { device_name: deviceName }
      : { instance_name: deviceName, device_name: deviceName };
  const res = await apiCall(whatsAppAdminPaths().create, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  const instanceId = res.data?.session_id || res.data?.instance_name;
  if (res.ok && instanceId && $('wapio-session-id')) {
    $('wapio-session-id').value = instanceId;
    if (res.data?.qr_image) showWapioQrImage(res.data.qr_image);
    showToast(
      whatsAppProvider === 'wapio'
        ? `Cihaz oluşturuldu — Session: ${instanceId}`
        : `Instance oluşturuldu: ${instanceId}`,
      'success',
    );
    await saveWapioSettings();
  } else {
    showToast(res.data?.message || 'Oluşturulamadı', 'error');
  }
}

async function wapioGetQr() {
  const sessionId = ($('wapio-session-id')?.value || '').trim();
  const deviceName = ($('wapio-device-name')?.value || 'roof-tattoo').trim();
  if (!sessionId) {
    showToast('Önce instance oluşturun veya adını girin', 'error');
    return;
  }
  const payload =
    whatsAppProvider === 'wapio'
      ? { session_id: sessionId, device_name: deviceName }
      : { instance_name: sessionId, session_id: sessionId };
  const res = await apiCall(whatsAppAdminPaths().qr, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  if (res.ok && res.data?.qr_image) {
    showWapioQrImage(res.data.qr_image);
    showToast('QR kod hazır — WhatsApp ile okutun', 'success');
    renderWapioConnectionStatus({
      state: 'pending',
      label: 'Beklemede',
      detail: 'QR kod okutulması bekleniyor',
    });
    startWapioStatusPolling({ intervalMs: 3000, stopWhenConnected: true });
  } else {
    showToast('QR kod alınamadı', 'error');
  }
}

async function wapioCheckSessionStatus() {
  await refreshWapioConnectionStatus();
}

async function wapioSaveWebhook() {
  const sessionId = ($('wapio-session-id')?.value || '').trim();
  const deviceName = ($('wapio-device-name')?.value || 'roof-tattoo').trim();
  const payload =
    whatsAppProvider === 'wapio'
      ? { session_id: sessionId, device_name: deviceName }
      : { instance_name: sessionId, session_id: sessionId };
  const res = await apiCall(whatsAppAdminPaths().webhook, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    showToast(`Webhook kaydedildi: ${res.data?.webhook || ''}`, 'success');
  } else {
    showToast('Webhook kaydedilemedi', 'error');
  }
}

async function runWapioCompatCheck() {
  if (whatsAppProvider !== 'wapio') {
    showToast('Evolution modunda Wapio uyumluluk testi kullanılmaz', 'info');
    return;
  }
  const btn = $('wapio-compat-check-btn');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Kontrol ediliyor…';
  }
  try {
    const res = await apiCall('/admin/wapio-compat-check');
    if (res.ok && res.data?.report) {
      renderWapioCompatReport(res.data.report);
      showToast(res.data.report.compatible ? 'API uyumlu' : 'Uyumsuzluk var — detaylara bakın', res.data.report.compatible ? 'success' : 'error');
    } else {
      showToast(res.data?.message || 'Kontrol başarısız', 'error');
    }
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-sync-alt"></i> Uyumluluk Kontrolü Çalıştır';
    }
  }
}

async function enterAdminDashboard(staff) {
  $('user-name').textContent = staff.name || '-';
  $('user-role').textContent = roleLabel(staff.role);
  setRoleVisibility(staff.role);
  sessionStorage.setItem(ADMIN_SESSION_ACTIVE_KEY, '1');
  setPage(true);
  startInactivityWatcher();
  startNotificationsPolling();
  await loadDashboard();
  consumePendingDeepLink();
}

// ---- Bildirimler ----
let notifPollTimer = null;
const NOTIF_POLL_MS = 60000;

function notifRelativeTime(iso) {
  if (!iso) return '';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';
  const diffMin = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (diffMin < 1) return 'az önce';
  if (diffMin < 60) return `${diffMin} dk önce`;
  const diffH = Math.round(diffMin / 60);
  if (diffH < 24) return `${diffH} sa önce`;
  const diffD = Math.round(diffH / 24);
  return `${diffD} gün önce`;
}

// Ana ekrandaki uygulama simgesinde okunmamış bildirim sayısı (destekleyen cihazlarda).
function syncAppIconBadge(count) {
  try {
    if (count > 0 && 'setAppBadge' in navigator) navigator.setAppBadge(count).catch(() => {});
    else if ('clearAppBadge' in navigator) navigator.clearAppBadge().catch(() => {});
  } catch {
    /* rozet desteklenmiyorsa sessizce geç */
  }
}

function renderNotifBadge(count) {
  syncAppIconBadge(count);
  const badge = $('notif-bell-badge');
  if (!badge) return;
  if (count > 0) {
    badge.textContent = count > 99 ? '99+' : String(count);
    badge.style.display = 'flex';
  } else {
    badge.style.display = 'none';
  }
}

function renderNotifList(notifications, isStudioAdmin) {
  const list = $('notif-panel-list');
  if (!list) return;
  if (!notifications.length) {
    list.innerHTML = '<p class="notif-empty">Bildirim yok</p>';
    return;
  }
  list.innerHTML = notifications.map((n) => {
    const who = isStudioAdmin && n.staff_name ? `${escapeHtml(n.staff_name)} — ` : '';
    return `
      <div class="notif-item ${n.read ? '' : 'unread'}" data-id="${n.id}">
        <div class="notif-item-title">${who}${escapeHtml(n.title)}</div>
        <div class="notif-item-message">${escapeHtml(n.message)}</div>
        <div class="notif-item-meta">${notifRelativeTime(n.created_at)}</div>
      </div>`;
  }).join('');
}

async function fetchNotifications() {
  try {
    const { ok, data } = await apiCall('/admin/notifications?limit=30', { method: 'GET' });
    if (!ok || !data.success) return;
    renderNotifBadge(data.unread_count || 0);
    const currentStaff = getAdminStaff();
    const isStudioAdmin = (currentStaff?.role === 'super_admin' || currentStaff?.role === 'tech_support');
    renderNotifList(data.notifications || [], isStudioAdmin);
  } catch (e) {
    console.error('fetchNotifications hata:', e);
  }
}

async function markNotificationRead(id) {
  try {
    await apiCall(`/admin/notifications/${id}/read`, { method: 'POST', noBusy: true });
  } catch (e) {
    console.error(e);
  }
}

function toggleNotifPanel(forceOpen) {
  const panel = $('notif-panel');
  const overlay = $('notif-panel-overlay');
  if (!panel) return;
  const willOpen = forceOpen !== undefined ? forceOpen : panel.style.display === 'none';
  panel.style.display = willOpen ? 'flex' : 'none';
  if (overlay) overlay.style.display = willOpen ? 'block' : 'none';
  if (willOpen) {
    fetchNotifications();
    refreshPushToggleState();
  }
}

// =========================
// PWA PUSH NOTIFICATIONS
// =========================

function urlBase64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; i++) outputArray[i] = rawData.charCodeAt(i);
  return outputArray;
}

async function getExistingPushSubscription() {
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) return null;
  try {
    const reg = await navigator.serviceWorker.ready;
    return await reg.pushManager.getSubscription();
  } catch {
    return null;
  }
}

async function refreshPushToggleState() {
  const btn = $('notif-push-toggle-btn');
  if (!btn) return;
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
    // iPhone/iPad'de push yalnızca ana ekrana eklenmiş uygulamada çalışır: düğmeyi
    // gizlemek yerine nedenini söyle. Diğer desteklemeyen tarayıcılarda gizli kalır.
    if (isIosDevice() && !isAdminStandalone()) {
      btn.style.display = '';
      btn.dataset.iosHint = '1';
      btn.innerHTML = '<i class="fas fa-mobile-alt"></i> Bildirim için önce ana ekrana ekleyin';
    } else {
      btn.style.display = 'none';
    }
    return;
  }
  delete btn.dataset.iosHint;
  const sub = await getExistingPushSubscription();
  const active = !!sub && Notification.permission === 'granted';
  btn.classList.toggle('active', active);
  btn.innerHTML = active
    ? '<i class="fas fa-bell-slash"></i> Bu cihazda bildirimleri kapat'
    : '<i class="fas fa-mobile-alt"></i> Bu cihaza bildirim gönder';
}

async function enablePushOnThisDevice() {
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
    showToast('Bu cihaz/tarayıcı push bildirimlerini desteklemiyor', 'error');
    return;
  }
  const permission = await Notification.requestPermission();
  if (permission !== 'granted') {
    showToast('Bildirim izni verilmedi', 'error');
    return;
  }
  const { ok, data } = await apiCall('/admin/push/vapid-public-key', { method: 'GET' });
  if (!ok || !data.success || !data.public_key) {
    showToast('Push bildirimleri şu an kullanılamıyor', 'error');
    return;
  }
  try {
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(data.public_key),
    });
    const json = sub.toJSON();
    const res = await apiCall('/admin/push/subscribe', {
      method: 'POST', noBusy: true,
      body: JSON.stringify({ endpoint: json.endpoint, keys: json.keys }),
    });
    if (!res.ok || !res.data.success) throw new Error(res.data?.message || 'Kaydedilemedi');
    showToast('Bu cihaz için bildirimler açıldı', 'success');
  } catch (e) {
    console.error('Push abonelik hatası:', e);
    showToast('Bildirimler açılamadı', 'error');
  }
  refreshPushToggleState();
}

async function disablePushOnThisDevice() {
  const sub = await getExistingPushSubscription();
  if (!sub) {
    refreshPushToggleState();
    return;
  }
  const endpoint = sub.endpoint;
  try {
    await sub.unsubscribe();
  } catch (e) {
    console.error('Push unsubscribe hatası:', e);
  }
  await apiCall('/admin/push/unsubscribe', {
    method: 'POST', noBusy: true,
    body: JSON.stringify({ endpoint }),
  });
  showToast('Bu cihazda bildirimler kapatıldı', 'success');
  refreshPushToggleState();
}

$('notif-push-toggle-btn')?.addEventListener('click', async (e) => {
  e.preventDefault();
  const btn = $('notif-push-toggle-btn');
  if (btn?.dataset.iosHint === '1') {
    showToast('Safari\'de Paylaş → Ana Ekrana Ekle ile uygulamayı yükleyin, bildirimi oradan açın', 'success');
    return;
  }
  if (btn) btn.disabled = true;
  try {
    const sub = await getExistingPushSubscription();
    const active = !!sub && Notification.permission === 'granted';
    if (active) {
      await disablePushOnThisDevice();
    } else {
      await enablePushOnThisDevice();
    }
  } finally {
    if (btn) btn.disabled = false;
  }
});

function startNotificationsPolling() {
  fetchNotifications();
  void refreshMyAppointmentsBadge();
  if (notifPollTimer) clearInterval(notifPollTimer);
  notifPollTimer = setInterval(() => {
    fetchNotifications();
    if (document.visibilityState === 'visible') void refreshMyAppointmentsBadge();
  }, NOTIF_POLL_MS);
}

function stopNotificationsPolling() {
  if (notifPollTimer) {
    clearInterval(notifPollTimer);
    notifPollTimer = null;
  }
  renderNotifBadge(0);
  updateNewRequestsBadge('my-appointments-badge', 0);
  toggleNotifPanel(false);
}

async function validateStoredAdminSession() {
  const token = getAdminToken();
  if (!token) return { ok: false, status: 401, staff: null };

  try {
    const res = await fetch(`${API_BASE}/admin/me`, {
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    });
    if (res.status === 401) {
      return { ok: false, status: 401, staff: null };
    }
    return { ok: res.ok, status: res.status, staff: getAdminStaff() };
  } catch {
    return { ok: false, status: 0, staff: getAdminStaff() };
  }
}

async function quickLogin() {
  if ($('login-error')) $('login-error').textContent = '';
  const btn = $('login-quick-btn');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Giriş yapılıyor...';
  }

  const { ok, status, staff } = await validateStoredAdminSession();

  if (btn) {
    btn.disabled = false;
    btn.innerHTML = '<i class="fas fa-sign-in-alt"></i> Giriş Yap';
  }

  if (!ok || status === 401 || !staff) {
    clearAdminSession({ keepRememberPrefs: true });
    if ($('login-error')) {
      $('login-error').textContent = 'Oturum süresi doldu. Lütfen telefon ve şifrenizle tekrar giriş yapın.';
    }
    updateLoginModeUI();
    initRememberMeForm();
    return;
  }

  await enterAdminDashboard(staff);
}

function switchLoginAccount() {
  if ($('login-error')) $('login-error').textContent = '';
  clearAdminSession();
  if ($('login-remember-me')) $('login-remember-me').checked = false;
  updateLoginModeUI();
}

async function login(phone, password, rememberMe = false) {
  const { ok, data } = await apiCall('/admin/login', {
    method: 'POST',
    body: JSON.stringify({ phone, password, remember_me: rememberMe }),
  });

  if (!ok || !data.success) {
    if ($('login-error')) $('login-error').textContent = data.message || 'Giriş başarısız';
    return;
  }

  setAdminSession(data.token, data.staff, rememberMe);
  if (rememberMe) {
    localStorage.setItem(ADMIN_REMEMBER_PHONE_KEY, phone);
  }

  await enterAdminDashboard(data.staff);
}

async function handleAdminLoginSubmit(e) {
  if (e) e.preventDefault();
  if ($('login-error')) $('login-error').textContent = '';
  const phone = parseTrMobile($('login-phone')?.value);
  const password = ($('login-password')?.value || '').trim();
  const rememberMe = !!$('login-remember-me')?.checked;
  if (!phone) {
    if ($('login-error')) $('login-error').textContent = 'Geçerli cep numarası girin (5XX XXX XX XX)';
    return;
  }
  await login(phone, password, rememberMe);
}

function logout({ soft = false } = {}) {
  stopInactivityWatcher();
  stopNotificationsPolling();
  syncAppIconBadge(0);
  // Bilerek sadece bu cihazda oturumu kapatir — baska bir cihazdaki
  // "Beni Hatirla" oturumunu etkilemez (token_version sunucu tarafinda
  // artirilmaz). Sifre degistirme/personel deaktivasyonu gibi gercekten
  // her yerden cikis gerektiren durumlar ayrica token_version'i artirir.
  const remember = isAdminRememberMe();
  if (soft && remember) {
    clearAdminSession({ keepRememberPrefs: true, softLogout: true });
  } else {
    clearAdminSession();
  }
  setPage(false);
  updateLoginModeUI();
}

function escapeHtml(text) {
  if (text === null || text === undefined) return '';
  const div = document.createElement('div');
  div.textContent = String(text);
  return div.innerHTML;
}

function formatPhonePretty(phone10) {
  const parsed = parseTrMobile(phone10);
  if (parsed) return `${parsed.slice(0, 3)} ${parsed.slice(3, 6)} ${parsed.slice(6, 8)} ${parsed.slice(8, 10)}`;
  // Turk numarasi degil (yurt disi) — son 10 haneyi almak yanlis bir
  // numara gosterirdi; tam basamaklari "+" ile oldugu gibi goster.
  const digits = String(phone10 || '').replace(/\D/g, '');
  return digits ? `+${digits}` : String(phone10 || '').trim();
}

function formatPhoneDisplay(phone) {
  const parsed = parseTrMobile(phone);
  if (parsed) return `0${formatPhonePretty(parsed)}`;
  const d = String(phone || '').replace(/\D/g, '');
  return d ? `+${d}` : '';
}

// Telefonu olmayan musteri: numara yerine @instagram, o da yoksa "Tel no yok".
function customerContactLabel(customer, fallback = '') {
  const phone = formatPhoneDisplay(customer?.phone);
  if (phone) return phone;
  if (customer?.instagram) return `@${customer.instagram}`;
  return fallback || 'Tel no yok';
}

// Liste/kart basligi: ad soyad; telefon yoksa yanina iletisim (@instagram / Tel no yok).
function customerDisplayName(customer) {
  const name = customer?.full_name || '';
  if (!name) return customerContactLabel(customer, '-');
  return formatPhoneDisplay(customer?.phone) ? name : `${name} · ${customerContactLabel(customer)}`;
}

function formatPersonName(name) {
  return String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => {
      const lower = word.toLocaleLowerCase('tr-TR');
      return lower.charAt(0).toLocaleUpperCase('tr-TR') + lower.slice(1);
    })
    .join(' ');
}

/** wa.me için uluslararası format (örn. 905551234567) */
function phoneToWhatsAppIntl(phone) {
  const parsed = parseTrMobile(phone);
  if (parsed) return `90${parsed}`;
  const digits = String(phone || '').replace(/\D/g, '');
  if (!digits) return null;
  if (digits.startsWith('90') && digits.length === 12 && digits[2] === '5') return digits;
  if (digits.startsWith('0') && digits.length === 11 && digits[1] === '5') return `90${digits.slice(1)}`;
  if (digits.length === 10 && digits.startsWith('5')) return `90${digits}`;
  // Yurt disi numara: ulke kodu dahil tam basamaklarla saklaniyor
  // (bkz. backend parse_mobile_number) — wa.me zaten "ulke kodu+numara"
  // rakam dizisi bekliyor, ek bir donusum gerekmiyor. Makul bir uzunluk
  // araligiyla (E.164 azami 15 hane) kaba bir gecerlilik kontrolu yeterli.
  if (digits.length >= 8 && digits.length <= 15) return digits;
  return null;
}

function buildWhatsAppChatUrl(phone) {
  const intl = phoneToWhatsAppIntl(phone);
  return intl ? `https://wa.me/${intl}` : null;
}

function renderWhatsAppBtnHtml(phone) {
  const waUrl = buildWhatsAppChatUrl(phone);
  if (waUrl) {
    return `<a class="action-btn whatsapp-btn" href="${escapeHtml(waUrl)}" target="_blank" rel="noopener noreferrer" title="WhatsApp'ta müşteriyle yazış">
      <i class="fab fa-whatsapp"></i> WhatsApp'ta Aç
    </a>`;
  }
  return `<button type="button" class="action-btn whatsapp-btn" disabled title="Telefon numarası yok">
    <i class="fab fa-whatsapp"></i> WhatsApp'ta Aç
  </button>`;
}

function renderTattooRequests(items, containerId = 'tattoo-requests-list', _unused = false, emptyMessage = '') {
  const container = $(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    const fallback = 'Bekleyen talep yok';
    container.innerHTML = `<p class="empty-message">${emptyMessage || fallback}</p>`;
    return;
  }

  container.innerHTML = items
    .map((tr) => {
      const createdAt = tr.created_at || '-';
      const customerName = formatPersonName((tr.customer?.full_name || '').trim() || 'Müşteri');
      const parsedPhone = parseTrMobile(tr.customer?.phone);
      // Yurt disi numaralarda son 10 haneyi almak yanlis bir numara
      // gosterirdi (kirpma) — tam basamaklari koruyoruz.
      const phoneDigits = parsedPhone || String(tr.customer?.phone || '').replace(/\D/g, '');
      const customerPhone = parsedPhone
        ? formatPhoneDisplay(parsedPhone)
        : (phoneDigits ? `+${phoneDigits}` : 'Telefon yok');
      const phoneHtml = phoneDigits
        ? `<a class="tr-customer-phone" href="tel:${parsedPhone ? '0' : '+'}${escapeHtml(phoneDigits)}"><i class="fas fa-phone"></i> ${escapeHtml(customerPhone)}</a>`
        : `<span class="tr-customer-phone is-missing"><i class="fas fa-phone"></i> Telefon yok</span>`;

      const statusRaw = String(tr.status || 'new');
      const statusLabel = statusRaw === 'new' ? 'Yeni' : statusRaw;

      const refNo = tr.reference_number ? escapeHtml(tr.reference_number) : '';
      const refBadge = refNo
        ? `<span class="tr-ref-code" title="Talep referansı — müşteriye iletin">${refNo}</span>`
        : '';

      const waBtn = renderWhatsAppBtnHtml(tr.customer?.phone);

      const isPreConsult = ['pre_consultation', 'Ön görüşme'].includes(tr.tattoo_style || '') || tr.body_area === 'Ön görüşme';
      const specRows = [
        ['Sanatçı', tr.staff?.name || '—'],
      ];
      if (!isPreConsult) {
        specRows.push(['Bölge', tr.body_area || 'Belirtilmedi']);
        specRows.push(['Boyut', tr.size || 'Belirtilmedi']);
      }
      if (tr.tattoo_style && !isPreConsult) specRows.push(['Stil', tr.tattoo_style]);
      if (tr.description) specRows.push(['Not', tr.description]);
      if (tr.loyalty_discount) {
        specRows.push([
          'Sadakat',
          `${tr.loyalty_discount.code} · %${tr.loyalty_discount.discount_percent}${tr.loyalty_discount.used ? ' (kullanıldı)' : ''}`,
        ]);
      }
      const specsHtml = specRows
        .map(([label, value]) => `
          <div class="tr-spec">
            <dt>${escapeHtml(label)}</dt>
            <dd>${escapeHtml(value)}</dd>
          </div>
        `)
        .join('');

      return `
        <div class="appointment-card tattoo-request-card status-pending" data-ref="${refNo}">
          <div class="tr-main">
            <div class="tr-topbar">
              <div class="tr-topbar-left">
                ${refBadge}
                <span class="tr-created"><i class="fas fa-calendar-alt"></i> ${escapeHtml(createdAt)}</span>
              </div>
              <div class="tr-topbar-right">
                ${isPreConsult ? '<span class="status-badge preconsult"><i class="fas fa-comments"></i> Ön Görüşme</span>' : ''}
                <span class="status-badge pending">${escapeHtml(statusLabel)}</span>
              </div>
            </div>

            <div class="tr-identity">
              <div class="tr-customer-name">${escapeHtml(customerName)}</div>
              ${phoneHtml}
            </div>

            <dl class="tr-specs">${specsHtml}</dl>
          </div>

          <div class="appointment-actions tattoo-request-actions">
            <button class="action-btn review-btn" data-schedule="${tr.id}">
              <i class="fas fa-calendar-plus"></i> Randevu Ver
            </button>
            <div class="tr-manage-row">
              <button type="button" class="action-btn edit-btn" data-edit="${tr.id}">
                <i class="fas fa-pen"></i> Düzenle
              </button>
              <button type="button" class="action-btn delete-btn" data-delete="${tr.id}">
                <i class="fas fa-trash"></i> Sil
              </button>
            </div>
            ${waBtn}
          </div>
        </div>
      `;
    })
    .join('');

  // Randevu ver: manuel randevu formunu müşteri/talep bilgileriyle açar
  container.querySelectorAll('button[data-schedule]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-schedule');
      const tr = items.find((item) => String(item.id) === String(id));
      if (!tr) return;
      openManualAppointmentModal({
        requestId: tr.id,
        referenceNumber: tr.reference_number || '',
        phone: tr.customer?.phone || '',
        name: tr.customer?.name || '',
        surname: tr.customer?.surname || '',
        staffId: tr.staff?.id || null,
      });
    });
  });

  container.querySelectorAll('button[data-edit]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-edit');
      const tr = items.find((item) => String(item.id) === String(id));
      if (tr) void openEditTattooRequestModal(tr);
    });
  });

  container.querySelectorAll('button[data-delete]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-delete');
      const tr = items.find((item) => String(item.id) === String(id));
      const ref = tr?.reference_number ? ` (${tr.reference_number})` : '';
      const okConfirm = await customConfirm(
        'Talebi sil',
        `Bu dövme talebi${ref} silinecek. Bu işlem geri alınamaz.`
      );
      if (!okConfirm) return;
      btn.disabled = true;
      try {
        const { ok, data } = await apiCall(`/admin/tattoo-requests/${id}`, { method: 'DELETE' });
        if (!ok || !data.success) {
          showToast(data.message || 'Talep silinemedi', 'error');
          return;
        }
        showToast(data.message || 'Talep silindi', 'success');
        await reloadNewTattooRequestPages();
          } finally {
        btn.disabled = false;
      }
    });
  });
}

function getTattooRefSearchParam(inputId) {
  const el = $(inputId);
  const q = (el?.value || '').trim().toUpperCase();
  return q ? `&reference=${encodeURIComponent(q)}` : '';
}

function getMyTattooRequestsQuery(refInputId, kind = 'standard') {
  const refQ = getTattooRefSearchParam(refInputId);
  const scopeQ = getLoggedInStaff()?.role === 'super_admin' ? '&scope=mine' : '';
  const kindQ = kind ? `&kind=${encodeURIComponent(kind)}` : '';
  return `?status=new${scopeQ}${refQ}${kindQ}`;
}

function updateNewRequestsBadge(badgeId, count) {
  const badge = $(badgeId);
  if (!badge) return;
  badge.textContent = String(count);
  badge.style.display = count > 0 ? 'inline-flex' : 'none';
}

async function refreshNewTattooRequestBadges() {
  if (!canAccessTattooRequests()) return;
  const staff = getLoggedInStaff();
  const mineQs = staff?.role === 'super_admin' ? '?status=new&scope=mine' : '?status=new';
  const requests = [
    apiCall(`/admin/tattoo-requests${mineQs}&kind=standard`, { method: 'GET' }),
    apiCall(`/admin/tattoo-requests${mineQs}&kind=undecided`, { method: 'GET' }),
    apiCall(`/admin/tattoo-requests${mineQs}&kind=pre_consultation`, { method: 'GET' }),
  ];
  if (staff?.role === 'super_admin') {
    requests.push(apiCall('/admin/tattoo-requests?status=new&kind=standard', { method: 'GET' }));
  }
  const [mineRes, undecidedRes, preconsultRes, allRes] = await Promise.all(requests);
  if (mineRes.ok && mineRes.data.success) {
    updateNewRequestsBadge('my-new-requests-badge', (mineRes.data.tattoo_requests || []).length);
  }
  if (undecidedRes.ok && undecidedRes.data.success) {
    updateNewRequestsBadge('undecided-requests-badge', (undecidedRes.data.tattoo_requests || []).length);
  }
  if (preconsultRes.ok && preconsultRes.data.success) {
    updateNewRequestsBadge('preconsult-requests-badge', (preconsultRes.data.tattoo_requests || []).length);
  }
  if (allRes?.ok && allRes.data.success) {
    updateNewRequestsBadge('all-new-requests-badge', (allRes.data.tattoo_requests || []).length);
  }
}

async function loadMyTattooRequests() {
  if (!canAccessTattooRequests()) return;
  const container = $('my-tattoo-requests-list');
  if (!container) return;
  container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';
  const qs = getMyTattooRequestsQuery('tattoo-ref-search');
  const { ok, data } = await apiCall(`/admin/tattoo-requests${qs}`, { method: 'GET' });
  if (!ok || !data.success) {
    container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  const items = data.tattoo_requests || [];
  updateNewRequestsBadge('my-new-requests-badge', items.length);
  renderTattooRequests(items, 'my-tattoo-requests-list', false);
}

async function loadKindTattooRequests(kind, containerId, refInputId, badgeId, emptyMessage) {
  if (!canAccessTattooRequests()) return;
  const container = $(containerId);
  if (!container) return;
  container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';
  const qs = getMyTattooRequestsQuery(refInputId, kind);
  const { ok, data } = await apiCall(`/admin/tattoo-requests${qs}`, { method: 'GET' });
  if (!ok || !data.success) {
    container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  const items = data.tattoo_requests || [];
  updateNewRequestsBadge(badgeId, items.length);
  renderTattooRequests(items, containerId, false, emptyMessage);
}

async function loadUndecidedRequests() {
  await loadKindTattooRequests(
    'undecided',
    'undecided-requests-list',
    'undecided-ref-search',
    'undecided-requests-badge',
    'Kararını henüz vermemiş talep yok'
  );
}

async function loadPreconsultRequests() {
  await loadKindTattooRequests(
    'pre_consultation',
    'preconsult-requests-list',
    'preconsult-ref-search',
    'preconsult-requests-badge',
    'Bekleyen ön görüşme talebi yok'
  );
}

async function loadAllTattooRequests() {
  if (getLoggedInStaff()?.role !== 'super_admin') return;
  const container = $('all-tattoo-requests-list');
  if (!container) return;
  container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';
  const refQ = getTattooRefSearchParam('all-tattoo-ref-search');
  const { ok, data } = await apiCall(`/admin/tattoo-requests?status=new&kind=standard${refQ}`, { method: 'GET' });
  if (!ok || !data.success) {
    container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  const items = data.tattoo_requests || [];
  updateNewRequestsBadge('all-new-requests-badge', items.length);
  renderTattooRequests(items, 'all-tattoo-requests-list', false);
}

async function reloadNewTattooRequestPages() {
  if (!canAccessTattooRequests()) return;
  await Promise.all([
    loadMyTattooRequests(),
    loadUndecidedRequests(),
    loadPreconsultRequests(),
  ]);
  if (getLoggedInStaff()?.role === 'super_admin') {
    await loadAllTattooRequests();
  }
}

function appointmentCardHtml(a) {
  const customer = customerDisplayName(a.customer);
  const artist   = a.staff?.name || '-';
  const tr       = a.tattoo_request || {};
  const price    = parseFloat(a.price || 0);
  const priceRow = price > 0
    ? `<div class="apt-detail-row">
         <span class="apt-detail-icon"><i class="fas fa-tag"></i></span>
         <span class="apt-detail-label">Fiyat:</span>
         <span class="apt-detail-value" style="color:var(--accent);font-weight:400;">${price.toLocaleString('tr-TR', { minimumFractionDigits: 2 })} ₺</span>
       </div>`
    : '';
  return `
    <div class="appointment-card status-${escapeHtml(a.status)}" data-apt-id="${a.id}">
      <div class="apt-card-top">
        <div class="apt-datetime">
          <div class="appointment-time"><i class="fas fa-clock"></i> ${escapeHtml(a.time)}</div>
        </div>
        <div class="apt-card-badges">
          ${appointmentSourceBadgeHtml(a.source)}
          ${tr.body_area === 'Ön görüşme' ? '<span class="status-badge preconsult"><i class="fas fa-comments"></i> Ön Görüşme</span>' : ''}
          <span class="status-badge ${escapeHtml(a.status)}">${escapeHtml(statusText(a.status))}</span>
        </div>
      </div>
      <div class="apt-card-body">
        <div class="apt-detail-row">
          <span class="apt-detail-icon"><i class="fas fa-user"></i></span>
          <span class="apt-detail-label">Müşteri:</span>
          <span class="apt-detail-value">${escapeHtml(customer)}</span>
        </div>
        <div class="apt-detail-row">
          <span class="apt-detail-icon"><i class="fas fa-paint-brush"></i></span>
          <span class="apt-detail-label">Sanatçı:</span>
          <span class="apt-detail-value">${escapeHtml(artist)}</span>
        </div>
        <div class="apt-detail-row">
          <span class="apt-detail-icon"><i class="fas fa-clock"></i></span>
          <span class="apt-detail-label">Süre:</span>
          <span class="apt-detail-value">${a.duration_minutes || 30} dk</span>
        </div>
        ${tr.body_area && tr.body_area !== 'Ön görüşme' ? `<div class="apt-detail-row">
          <span class="apt-detail-icon"><i class="fas fa-map-marker-alt"></i></span>
          <span class="apt-detail-label">Bölge:</span>
          <span class="apt-detail-value">${escapeHtml(tr.body_area)}</span>
        </div>` : ''}
        ${priceRow}
        ${googlePriceHintRow(a)}
      </div>
      <div class="apt-card-footer">
        ${renderAppointmentStatusControls(a.id, a.status, a)}
        ${renderWhatsAppBtnHtml(a.customer?.phone)}
      </div>
    </div>`;
}

function renderAppointmentsGrouped(containerId, items) {
  const container = $(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = '<p class="empty-message">Kayıt yok</p>';
    return;
  }

  // Tarihe göre grupla
  const groups = {};
  items.forEach((a) => {
    if (!groups[a.date]) groups[a.date] = [];
    groups[a.date].push(a);
  });

  // Tarihleri sırala (en yakın önce)
  const sortedDates = Object.keys(groups).sort((x, y) => {
    const parse = (s) => { const [d,m,yr] = s.split('.'); return new Date(yr, m-1, d); };
    return parse(x) - parse(y);
  });

  let html = '';
  sortedDates.forEach((date) => {
    const dayItems = groups[date];
    const { label, dayName, dayNum, monthName, year } = formatDateParts(date);
    const isToday = (() => {
      const [d,m,y] = date.split('.').map(Number);
      const t = new Date(); return t.getFullYear()===y && t.getMonth()+1===m && t.getDate()===d;
    })();
    html += `<div class="apt-date-group">
      <div class="apt-date-card${isToday ? ' apt-date-card--today' : ''}">
        <div class="apt-date-card-left">
          <span class="apt-date-num">${dayNum}</span>
          <span class="apt-date-month">${monthName} ${year}</span>
        </div>
        <div class="apt-date-card-right">
          <span class="apt-date-dayname">${dayName}</span>
          <span class="apt-date-count">${dayItems.length} randevu</span>
        </div>
      </div>
      <div class="apt-date-cards">`;
    dayItems.forEach((a) => {
      html += appointmentCardHtml(a);
    });
    html += `</div></div>`;
  });

  container.innerHTML = html;
  bindAppointmentStatusControls(container);
}

function formatDateParts(dateStr) {
  const [d, m, y] = dateStr.split('.').map(Number);
  const months = ['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık'];
  const days   = ['Pazar','Pazartesi','Salı','Çarşamba','Perşembe','Cuma','Cumartesi'];
  const dateObj = new Date(y, m - 1, d);
  return {
    label:     `${d} ${months[m-1]} ${y}`,
    dayNum:    String(d).padStart(2, '0'),
    monthName: months[m - 1],
    year:      y,
    dayName:   days[dateObj.getDay()],
  };
}

function renderAppointments(containerId, items) {
  const container = $(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = '<p class="empty-message">Kayıt yok</p>';
    return;
  }

  container.innerHTML = items
    .map((a) => {
      const customer = customerDisplayName(a.customer);
      const artist = a.staff?.name || '-';
      const tr = a.tattoo_request || {};
      const price = parseFloat(a.price || 0);
      const priceRow = price > 0
        ? `<div class="apt-detail-row">
             <span class="apt-detail-icon"><i class="fas fa-tag"></i></span>
             <span class="apt-detail-label">Fiyat:</span>
             <span class="apt-detail-value" style="color:var(--accent);font-weight:400;">${price.toLocaleString('tr-TR', { minimumFractionDigits: 2 })} ₺</span>
           </div>`
        : '';

      return `
        <div class="appointment-card status-${escapeHtml(a.status)}">
          <div class="apt-card-top">
            <div class="apt-datetime">
              <div class="appointment-date"><i class="fas fa-calendar-alt"></i> ${escapeHtml(a.date)}</div>
              <div class="appointment-time"><i class="fas fa-clock"></i> ${escapeHtml(a.time)}</div>
            </div>
            <div class="apt-card-badges">
              ${appointmentSourceBadgeHtml(a.source)}
              ${tr.body_area === 'Ön görüşme' ? '<span class="status-badge preconsult"><i class="fas fa-comments"></i> Ön Görüşme</span>' : ''}
              <span class="status-badge ${escapeHtml(a.status)}">${escapeHtml(statusText(a.status))}</span>
            </div>
          </div>
          <div class="apt-card-body">
            <div class="apt-detail-row">
              <span class="apt-detail-icon"><i class="fas fa-user"></i></span>
              <span class="apt-detail-label">Müşteri:</span>
              <span class="apt-detail-value">${escapeHtml(customer)}</span>
            </div>
            <div class="apt-detail-row">
              <span class="apt-detail-icon"><i class="fas fa-paint-brush"></i></span>
              <span class="apt-detail-label">Sanatçı:</span>
              <span class="apt-detail-value">${escapeHtml(artist)}</span>
            </div>
            <div class="apt-detail-row">
              <span class="apt-detail-icon"><i class="fas fa-clock"></i></span>
              <span class="apt-detail-label">Süre:</span>
              <span class="apt-detail-value">${a.duration_minutes || 30} dk</span>
            </div>
            ${tr.body_area && tr.body_area !== 'Ön görüşme' ? `<div class="apt-detail-row">
              <span class="apt-detail-icon"><i class="fas fa-map-marker-alt"></i></span>
              <span class="apt-detail-label">Bölge:</span>
              <span class="apt-detail-value">${escapeHtml(tr.body_area)}</span>
            </div>` : ''}
            ${priceRow}
            ${googlePriceHintRow(a)}
          </div>
          <div class="apt-card-footer">
            ${renderAppointmentStatusControls(a.id, a.status, a)}
            ${renderWhatsAppBtnHtml(a.customer?.phone)}
          </div>
        </div>
      `;
    })
    .join('');

  bindAppointmentStatusControls(container);
}

async function loadDashboard() {
  showSection('dashboard');
  const { ok, data } = await apiCall('/admin/dashboard', { method: 'GET' });
  if (!ok || !data.success) {
    showToast(data.message || 'Dashboard yüklenemedi', 'error');
    return;
  }
  const d = data.dashboard;
  $('dashboard-date').textContent = d.date || '-';
  $('stat-today-total').textContent = d.today.total ?? 0;
  $('stat-today-pending').textContent = d.today.pending ?? 0;
  $('stat-today-confirmed').textContent = d.today.confirmed ?? 0;
  $('stat-today-completed').textContent = d.today.completed ?? 0;

  // Today's appointments list (tamamlananlar Geçmiş Randevular'da)
  const today = formatTodayDdMmYyyy();
  const ap = await apiCall(
    `/admin/appointments?date=${encodeURIComponent(today)}&exclude_completed=true`,
    { method: 'GET' }
  );
  if (ap.ok && ap.data.success) {
    renderAppointments('today-appointments', ap.data.appointments || []);
  } else {
    $('today-appointments').innerHTML = '<p class="empty-message">Yüklenemedi</p>';
  }

  // Sidebar badge'lerini arka planda güncelle (dashboard'da görünür olsun)
  if (canAccessTattooRequests()) {
    refreshNewTattooRequestBadges();
  }
}

async function loadAppointments() {
  const container = $('all-appointments');
  if (!container) return;
  container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';

  const status = $('filter-status')?.value || '';
  const start = $('appointments-start-date')?.value || '';
  const end = $('appointments-end-date')?.value || '';

  const qs = new URLSearchParams();
  if (status) {
    qs.set('status', status);
  } else {
    // Durum seçilmemişse tamamlananları hariç tut — onlar Geçmiş Randevular'da
    qs.set('exclude_completed', 'true');
  }
  if (start) qs.set('start_date', start);
  if (end) qs.set('end_date', end);

  const { ok, data } = await apiCall(`/admin/appointments?${qs.toString()}`, { method: 'GET' });
  if (!ok || !data.success) {
    container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  _appointmentsData = data.appointments || [];
  _appointmentsOffDays = data.time_offs || [];
  renderAppointmentsGrouped('all-appointments', _appointmentsData);

  // Tabloyu liste ile senkronla: randevuların olduğu haftaya konumlan
  setWeekStart('all-appointments-table', pickRelevantWeekStart([
    ..._appointmentsData,
    ..._appointmentsOffDays,
  ]));

  // Tablo görünümü aktifse onu da güncelle
  const tableView = $('appointments-table-view');
  if (tableView && tableView.style.display !== 'none') {
    void renderAppointmentsTable(_appointmentsData, 'all-appointments-table');
  }
  refreshMonthViewsIfVisible();
}

// =============================================
// TABLE VIEW
// =============================================
function timeToMinutes(t) {
  const [h, m] = t.split(':').map(Number);
  return h * 60 + m;
}
function minutesToTime(mins) {
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}`;
}

const DEFAULT_SCHEDULE_START_MINS = 9 * 60;   // 09:00
const DEFAULT_SCHEDULE_END_MINS = 24 * 60;    // 24:00 (son slot 23:30)

function buildScheduleTimeSlots(startMins = DEFAULT_SCHEDULE_START_MINS, endMins = DEFAULT_SCHEDULE_END_MINS) {
  const times = [];
  for (let m = startMins; m < endMins; m += 30) {
    times.push(minutesToTime(m));
  }
  return times;
}

function getTableStaffIdForHours(tableContainerId) {
  if (tableContainerId === 'all-appointments-table-container') {
    const v = $('all-appointments-staff-filter')?.value;
    return v ? parseInt(v, 10) : null;
  }
  try {
    const staff = getAdminStaff();
    return staff?.id != null ? parseInt(staff.id, 10) : null;
  } catch {
    return null;
  }
}

function extendRangeFromAppointment(range, apt) {
  if (!apt?.time) return range;
  const st = timeToMinutes(apt.time.slice(0, 5));
  const en = st + (apt.duration_minutes || 30);
  return {
    start: Math.min(range.start, st),
    end: Math.max(range.end, en),
  };
}

/** Randevu varsayılan takvim aralığının dışındaysa sütunlara ekle */
function ensureAppointmentTimesInGrid(times, appointmentsInWeek) {
  const set = new Set(times);
  let minM = times.length ? timeToMinutes(times[0]) : DEFAULT_SCHEDULE_START_MINS;
  let maxM = times.length ? timeToMinutes(times[times.length - 1]) + 30 : DEFAULT_SCHEDULE_END_MINS;

  (appointmentsInWeek || []).forEach((apt) => {
    if (!apt?.time) return;
    const st = timeToMinutes(apt.time.slice(0, 5));
    const en = st + (apt.duration_minutes || 30);
    minM = Math.min(minM, st);
    maxM = Math.max(maxM, en);
    for (let m = st; m < en; m += 30) {
      set.add(minutesToTime(m));
    }
  });

  return [...set].sort((a, b) => timeToMinutes(a) - timeToMinutes(b));
}

let _appointmentsData    = [];   // Randevular section
let _allAppointmentsData = [];   // Tüm Randevular section
let _appointmentsOffDays = [];
let _allAppointmentsOffDays = [];
const _tableWeekStartByContainer = {};

function normalizeDateOnly(d) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}
function addDays(base, days) {
  const d = new Date(base.getTime());
  d.setDate(d.getDate() + days);
  return d;
}
function formatTrDate(d) {
  return `${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')}.${d.getFullYear()}`;
}
function formatWeekDayShort(d) {
  return new Intl.DateTimeFormat('tr-TR', { weekday: 'short' }).format(d);
}
/** Takvim haftası: Pazartesi başlangıç */
function getMondayOfWeek(dateObj) {
  const d = normalizeDateOnly(dateObj);
  const dow = d.getDay(); // 0 Pazar, 1 Pazartesi
  const diff = dow === 0 ? -6 : 1 - dow;
  return addDays(d, diff);
}

function getWeekStart(tableContainerId) {
  if (!_tableWeekStartByContainer[tableContainerId]) {
    _tableWeekStartByContainer[tableContainerId] = getMondayOfWeek(new Date());
  }
  return normalizeDateOnly(_tableWeekStartByContainer[tableContainerId]);
}

function setWeekStart(tableContainerId, dateObj) {
  _tableWeekStartByContainer[tableContainerId] = getMondayOfWeek(dateObj);
}

/** "gg.aa.yyyy" -> Date (geçersizse null) */
function parseTrDate(s) {
  const parts = String(s || '').split('.');
  if (parts.length !== 3) return null;
  const d = parseInt(parts[0], 10);
  const mo = parseInt(parts[1], 10);
  const y = parseInt(parts[2], 10);
  if (!d || !mo || !y) return null;
  return new Date(y, mo - 1, d);
}

/** Tablo görünümünü liste ile senkron tutmak için: randevuların bulunduğu haftaya konumlan.
 *  Öncelik bugünden itibaren en yakın gelecekteki randevu, yoksa en yakın geçmiş randevu. */
function pickRelevantWeekStart(items) {
  const dates = (items || [])
    .map((a) => parseTrDate(a.date))
    .filter(Boolean)
    .map(normalizeDateOnly);
  if (!dates.length) return getMondayOfWeek(new Date());
  const today = normalizeDateOnly(new Date());
  const upcoming = dates.filter((d) => d >= today).sort((a, b) => a - b);
  const chosen = upcoming.length ? upcoming[0] : dates.sort((a, b) => b - a)[0];
  return getMondayOfWeek(chosen);
}

/** Çakışan randevular için sütun yerleşimi (Google Calendar tarzı) */
function layoutOverlappingEvents(dayAppointments) {
  const events = dayAppointments
    .filter((a) => a?.time)
    .map((a) => ({
      apt: a,
      start: timeToMinutes(a.time.slice(0, 5)),
      end: timeToMinutes(a.time.slice(0, 5)) + (a.duration_minutes || 30),
    }))
    .sort((a, b) => a.start - b.start || b.end - a.end);

  const clusters = [];
  let cluster = [];
  let clusterEnd = -1;

  events.forEach((ev) => {
    if (cluster.length && ev.start >= clusterEnd) {
      clusters.push(cluster);
      cluster = [];
      clusterEnd = -1;
    }
    cluster.push(ev);
    clusterEnd = Math.max(clusterEnd, ev.end);
  });
  if (cluster.length) clusters.push(cluster);

  const laidOut = [];
  clusters.forEach((cl) => {
    const columnEnds = [];
    cl.forEach((ev) => {
      let col = 0;
      while (columnEnds[col] && columnEnds[col] > ev.start) col += 1;
      columnEnds[col] = ev.end;
      ev.col = col;
    });
    const totalCols = columnEnds.length || 1;
    cl.forEach((ev) => {
      ev.totalCols = totalCols;
      laidOut.push(ev);
    });
  });

  return laidOut;
}

function formatGcalDayHeader(dateObj) {
  const day = new Intl.DateTimeFormat('tr-TR', { weekday: 'short' }).format(dateObj).replace('.', '').toUpperCase();
  return { day, dateNum: dateObj.getDate() };
}

function formatGcalMonthYear(dateObj) {
  const raw = new Intl.DateTimeFormat('tr-TR', { month: 'long', year: 'numeric' }).format(dateObj);
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

function mapTimeOffsToGridItems(timeOffs, gridStart, lastSlotStart) {
  const startFallback = gridStart || '10:00';
  const endMinsFallback = timeToMinutes(lastSlotStart || '19:00') + 60;
  return (timeOffs || []).map((t) => {
    const isFull = !!(t.is_full_day || !t.start_time);
    const start = isFull ? startFallback : t.start_time;
    const startMins = timeToMinutes(start);
    const endMins = isFull
      ? endMinsFallback
      : timeToMinutes(t.end_time || start);
    const duration = Math.max(endMins - startMins, 30);
    const label = t.reason ? `Off Day · ${t.reason}` : 'Off Day';
    return {
      id: `off-${t.id}`,
      kind: 'off_day',
      date: t.date,
      time: start,
      duration_minutes: duration,
      status: 'off_day',
      source: 'off_day',
      customer: { full_name: label },
      staff: t.staff || {},
    };
  });
}

function offDaysForTable(tableContainerId) {
  return tableContainerId === 'all-appointments-table-container'
    ? _allAppointmentsOffDays
    : _appointmentsOffDays;
}

// Acik renkli zeminlerde (Muz/sari gibi) beyaz yazi okunmaz: koyu yazi kullan.
function isLightColor(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
  if (!m) return false;
  const n = parseInt(m[1], 16);
  const lum = (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
  return lum > 0.62;
}

function buildGcalEventBlock(ev, gridStartMins, slotHeight) {
  const a = ev.apt;
  const startMins = ev.start;
  const duration = a.duration_minutes || 30;
  const topPx = ((startMins - gridStartMins) / 30) * slotHeight;
  const heightPx = Math.max((duration / 30) * slotHeight - 3, slotHeight < 40 ? 14 : 28);
  const widthPct = 100 / ev.totalCols;
  const leftPct = ev.col * widthPct;

  const statusColors = {
    confirmed: 'gcal-event--confirmed',
    pending: 'gcal-event--pending',
    completed: 'gcal-event--completed',
    cancelled: 'gcal-event--cancelled',
    off_day: 'gcal-event--offday',
  };
  const statusClass = statusColors[a.status] || 'gcal-event--default';

  const customer = a.kind === 'off_day'
    ? (a.customer?.full_name || 'Off Day')
    : (a.customer?.full_name || customerContactLabel(a.customer, 'Müşteri'));
  const phone = a.kind === 'off_day' ? '' : customerContactLabel(a.customer);
  const tr = a.tattoo_request || {};
  const detailParts = [tr.description, tr.body_area, tr.size].filter(Boolean);
  const detailLine = detailParts.join(' · ');
  const startT = a.time.slice(0, 5);
  const endT = minutesToTime(startMins + duration);

  const sourceLabel = appointmentSourceText(a.source);
  // Renk Google Takvim'deki gibi sanatciya gore; durum baslik onekiyle (✓ ⏳ 🚫) gosterilir.
  const isOff = a.kind === 'off_day';
  const colorStyle = !isOff && a.staff?.color_hex
    ? `background:${escapeHtml(a.staff.color_hex)};border-left-color:rgba(255,255,255,0.55);`
    : '';
  const statusMark = { completed: '✓ ', pending: '⏳ ' }[a.status] || '';
  const fade = a.status === 'cancelled' ? 'opacity:0.45;' : '';
  const lightClass = colorStyle && isLightColor(a.staff.color_hex) ? ' gcal-event--light' : '';
  const refAttr = isOff ? '' : ` data-apt-ref="${escapeHtml(String(a.id))}"`;
  return `<div class="gcal-event ${colorStyle ? '' : statusClass}${lightClass}"${refAttr} style="top:${topPx}px;height:${heightPx}px;left:calc(${leftPct}% + 2px);width:calc(${widthPct}% - 4px);${colorStyle}${fade}" title="${escapeHtml(customer)} · ${escapeHtml(sourceLabel)}">
    <div class="gcal-event-title">${statusMark}${escapeHtml(customer)}</div>
    ${phone ? `<div class="gcal-event-line">${escapeHtml(phone)}</div>` : ''}
    ${detailLine ? `<div class="gcal-event-line">${escapeHtml(detailLine)}</div>` : ''}
    ${a.staff?.name ? `<div class="gcal-event-line gcal-event-staff">${escapeHtml(a.staff.name)}</div>` : ''}
    <div class="gcal-event-time">${startT} – ${endT} · ${escapeHtml(sourceLabel)}</div>
  </div>`;
}

async function renderAppointmentsTable(itemsRaw, tableContainerId) {
  let SLOT_HEIGHT = 48;
  let items = [...(itemsRaw || [])];
  const wrap = $(tableContainerId);
  if (!wrap) return;

  const weekStart = getWeekStart(tableContainerId);
  const weekDates = Array.from({ length: 7 }, (_, i) => addDays(weekStart, i));
  const weekDateStrings = weekDates.map(formatTrDate);
  const weekDateSet = new Set(weekDateStrings);
  const todayStr = formatTrDate(normalizeDateOnly(new Date()));

  items = items.filter((a) => a.date && weekDateSet.has(a.date));

  const staffIdForHours = getTableStaffIdForHours(tableContainerId);
  let times = buildScheduleTimeSlots();
  let offs = offDaysForTable(tableContainerId);
  if (staffIdForHours) {
    offs = offs.filter((t) => !t.staff?.id || Number(t.staff.id) === Number(staffIdForHours));
  }
  const offItems = mapTimeOffsToGridItems(offs, times[0], times[times.length - 1]);
  items = items.concat(offItems.filter((a) => a.date && weekDateSet.has(a.date)));
  times = ensureAppointmentTimesInGrid(times, items);

  if (!times.length) times = buildScheduleTimeSlots();
  // Telefonda gun ekrana sigsin: yukseklik ekrana gore kucultulur (asagi kaydirma yok).
  if (isMobileMonthView()) {
    SLOT_HEIGHT = Math.max(16, Math.min(48, Math.floor((window.innerHeight * 0.62) / times.length)));
  }

  const gridStartMins = timeToMinutes(times[0]);
  const gridEndMins = timeToMinutes(times[times.length - 1]) + 30;
  const totalHeight = times.length * SLOT_HEIGHT;
  const monthLabel = formatGcalMonthYear(weekDates[3] || weekDates[0]);
  const rangeLabel = `${weekDateStrings[0]} – ${weekDateStrings[6]}`;

  const itemsByDate = {};
  weekDateStrings.forEach((d) => { itemsByDate[d] = []; });
  items.forEach((a) => {
    if (itemsByDate[a.date]) itemsByDate[a.date].push(a);
  });

  const now = new Date();
  const nowMins = now.getHours() * 60 + now.getMinutes();

  const dayHeaders = weekDates.map((dateObj, i) => {
    const { day, dateNum } = formatGcalDayHeader(dateObj);
    const isToday = weekDateStrings[i] === todayStr;
    return `<div class="gcal-day-head${isToday ? ' gcal-day-head--today' : ''}">
      <span class="gcal-day-name">${escapeHtml(day)}</span>
      <span class="gcal-day-num">${dateNum}</span>
    </div>`;
  }).join('');

  const timeGutter = times.map((t, idx) => {
    const isHour = t.endsWith(':00');
    const firstClass = idx === 0 ? ' gcal-time-slot--first' : '';
    return `<div class="gcal-time-slot${isHour ? ' gcal-time-slot--hour' : ''}${firstClass}" style="height:${SLOT_HEIGHT}px">
      ${isHour ? `<span>${t}</span>` : ''}
    </div>`;
  }).join('');

  const dayColumns = weekDates.map((dateObj, idx) => {
    const dateStr = weekDateStrings[idx];
    const isToday = dateStr === todayStr;

    const slotLines = times.map(() =>
      `<div class="gcal-grid-line" style="height:${SLOT_HEIGHT}px"></div>`
    ).join('');

    const laidOut = layoutOverlappingEvents(itemsByDate[dateStr] || []);
    const eventsHtml = laidOut
      .map((ev) => buildGcalEventBlock(ev, gridStartMins, SLOT_HEIGHT))
      .join('');

    let nowLine = '';
    if (isToday && nowMins >= gridStartMins && nowMins <= gridEndMins) {
      const nowTop = ((nowMins - gridStartMins) / 30) * SLOT_HEIGHT;
      nowLine = `<div class="gcal-now-line" style="top:${nowTop}px"></div>`;
    }

    return `<div class="gcal-day-col${isToday ? ' gcal-day-col--today' : ''}">
      <div class="gcal-slots-bg" style="height:${totalHeight}px">${slotLines}</div>
      <div class="gcal-events-layer" style="height:${totalHeight}px">${eventsHtml}${nowLine}</div>
    </div>`;
  }).join('');

  wrap.innerHTML = `
    <div class="sch-week-nav gcal-week-nav">
      <button type="button" class="sch-week-btn secondary" data-week-nav="today">Bugün</button>
      <div class="gcal-week-nav-center">
        <button type="button" class="gcal-nav-arrow" data-week-nav="prev" aria-label="Önceki hafta">‹</button>
        <div class="gcal-month-label">${escapeHtml(monthLabel)}</div>
        <button type="button" class="gcal-nav-arrow" data-week-nav="next" aria-label="Sonraki hafta">›</button>
      </div>
      <div class="sch-week-range">${escapeHtml(rangeLabel)}</div>
    </div>
    <div class="gcal-scroll">
      <div class="gcal-grid">
        <div class="gcal-header">
          <div class="gcal-corner"><span class="gcal-tz">GMT+3</span></div>
          <div class="gcal-days-header">${dayHeaders}</div>
        </div>
        <div class="gcal-body">
          <div class="gcal-times">${timeGutter}</div>
          <div class="gcal-days" style="height:${totalHeight}px">${dayColumns}</div>
        </div>
      </div>
    </div>`;

  const nav = (dir) => {
    if (dir === 'today') {
      setWeekStart(tableContainerId, new Date());
    } else {
      const offset = dir === 'prev' ? -7 : 7;
      setWeekStart(tableContainerId, addDays(getWeekStart(tableContainerId), offset));
    }
    void renderAppointmentsTable(itemsRaw, tableContainerId);
  };
  wrap.querySelector('[data-week-nav="prev"]')?.addEventListener('click', () => nav('prev'));
  wrap.querySelector('[data-week-nav="next"]')?.addEventListener('click', () => nav('next'));
  wrap.querySelector('[data-week-nav="today"]')?.addEventListener('click', () => nav('today'));
  wrap.querySelectorAll('.gcal-event[data-apt-ref]').forEach((el) => {
    el.style.cursor = 'pointer';
    el.addEventListener('click', () => {
      const apt = items.find((x) => String(x.id) === el.getAttribute('data-apt-ref') && x.kind !== 'off_day');
      if (apt) openAppointmentDetail(apt);
    });
  });
}

// =============================================
// AYLIK GORUNUM (Google Takvim tarzi, ufak sanatci-renkli etiketler)
// =============================================
const _monthStartByContainer = {};
const MONTH_CHIP_LIMIT_DESKTOP = 4;
const MONTH_CHIP_LIMIT_MOBILE = 3;

function monthStartFor(containerId) {
  if (!_monthStartByContainer[containerId]) {
    const n = new Date();
    _monthStartByContainer[containerId] = new Date(n.getFullYear(), n.getMonth(), 1);
  }
  return _monthStartByContainer[containerId];
}

function isMobileMonthView() {
  return window.matchMedia('(max-width: 700px)').matches;
}

function monthItemsFor(containerId) {
  const isAll = containerId === 'all-appointments-month-container';
  const apts = (isAll ? _allAppointmentsData : _appointmentsData) || [];
  const offs = (isAll ? _allAppointmentsOffDays : _appointmentsOffDays) || [];
  const staffFilter = isAll ? ($('all-appointments-staff-filter')?.value || '') : '';
  const aptItems = apts.filter((a) => !staffFilter || String(a.staff?.id) === String(staffFilter));
  const offItems = offs
    .filter((t) => !staffFilter || !t.staff?.id || String(t.staff.id) === String(staffFilter))
    .map((t) => ({
      id: `off-${t.id}`,
      kind: 'off_day',
      date: t.date,
      time: t.is_full_day || !t.start_time ? '00:00' : t.start_time,
      status: 'off_day',
      customer: { full_name: t.reason ? `Off · ${t.reason}` : 'Off Day' },
      staff: t.staff || {},
      _offLabel: `${t.staff?.name ? t.staff.name.split(' ')[0] + ' · ' : ''}Off Day${t.reason ? ' · ' + t.reason : ''}`,
    }));
  return aptItems.concat(offItems);
}

// "14:00–16:30": baslangic + sure.
function timeRangeLabel(a) {
  const start = String(a.time || '').slice(0, 5);
  const dur = parseInt(a.duration_minutes, 10);
  if (!/^\d{2}:\d{2}$/.test(start) || !dur) return start;
  const end = (timeToMinutes(start) + dur) % (24 * 60);
  return `${start}–${minutesToTime(end)}`;
}

function monthChipHtml(a, mobile, showArtist = false) {
  const isOff = a.kind === 'off_day';
  const hex = isOff ? '#616161' : (a.staff?.color_hex || '#616161');
  const light = !isOff && isLightColor(hex);
  const first = (a.customer?.full_name || '').trim() || customerContactLabel(a.customer, 'Müşteri');
  const mark = { completed: '✓ ', pending: '⏳ ' }[a.status] || '';
  // Tum Randevular: Google Takvim basligi gibi "Sanatci · Musteri" (renk de sanatciyi gosterir).
  const artistName = String(a.staff?.name || '').trim();
  const artist = showArtist === 'initial'
    ? artistName.charAt(0).toLocaleUpperCase('tr-TR')
    : (showArtist ? artistName.split(/\s+/)[0] : '');
  const who = artist ? `${artist} · ${first}` : first;
  const label = isOff ? a._offLabel : `${mobile ? '' : `${String(a.time).slice(0, 5)} `}${mark}${who}`;
  const fade = a.status === 'cancelled' ? 'opacity:.45;' : '';
  return `<button type="button" class="month-chip${light ? ' month-chip--light' : ''}${isOff ? ' month-chip--off' : ''}" data-apt-ref="${escapeHtml(String(a.id))}" style="background:${escapeHtml(hex)};${fade}" title="${escapeHtml(`${String(a.time).slice(0, 5)} · ${a.staff?.name ? a.staff.name + ' · ' : ''}${first}`)}">${escapeHtml(label)}</button>`;
}

function renderAppointmentsMonth(containerId) {
  const wrap = $(containerId);
  if (!wrap) return;
  const start = monthStartFor(containerId);
  const year = start.getFullYear();
  const month = start.getMonth();
  const mobile = isMobileMonthView();
  const limit = mobile ? MONTH_CHIP_LIMIT_MOBILE : MONTH_CHIP_LIMIT_DESKTOP;
  const gridStart = getMondayOfWeek(start);
  const last = new Date(year, month + 1, 0);
  const weeks = Math.ceil(((getMondayOfWeek(last).getTime() - gridStart.getTime()) / 86400000 + 7) / 7);
  // Tum Randevular: sanatci adi; Randevularim: yalniz bas harf.
  const showArtist = containerId === 'all-appointments-month-container' ? 'name' : 'initial';
  const items = monthItemsFor(containerId);
  const byDate = {};
  items.forEach((a) => { (byDate[a.date] = byDate[a.date] || []).push(a); });
  Object.values(byDate).forEach((list) => list.sort((x, y) => String(x.time).localeCompare(String(y.time))));

  const todayStr = formatTrDate(normalizeDateOnly(new Date()));
  const monthNames = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık'];
  const dayNames = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz'];
  let cells = '';
  for (let i = 0; i < weeks * 7; i++) {
    const d = addDays(gridStart, i);
    const ds = formatTrDate(d);
    const list = byDate[ds] || [];
    const outside = d.getMonth() !== month;
    const shown = list.slice(0, limit).map((a) => monthChipHtml(a, mobile, showArtist)).join('');
    const more = list.length > limit ? `<span class="month-more">+${list.length - limit}</span>` : '';
    cells += `<div class="month-cell${outside ? ' is-outside' : ''}${ds === todayStr ? ' is-today' : ''}" data-date="${ds}">
      <span class="month-daynum">${d.getDate()}</span>${shown}${more}
    </div>`;
  }
  wrap.innerHTML = `<div class="month-nav">
      <button type="button" class="month-nav-btn" data-month-nav="-1" aria-label="Önceki ay"><i class="fas fa-chevron-left"></i></button>
      <div class="month-title">${monthNames[month]} ${year}</div>
      <button type="button" class="month-nav-btn" data-month-nav="1" aria-label="Sonraki ay"><i class="fas fa-chevron-right"></i></button>
      <button type="button" class="month-today-btn" data-month-nav="0">Bugün</button>
    </div>
    <div class="month-grid">
      ${dayNames.map((n) => `<div class="month-dow">${n}</div>`).join('')}
      ${cells}
    </div>`;

  wrap.querySelectorAll('[data-month-nav]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const dir = parseInt(btn.getAttribute('data-month-nav'), 10);
      if (dir === 0) {
        const n = new Date();
        _monthStartByContainer[containerId] = new Date(n.getFullYear(), n.getMonth(), 1);
      } else {
        _monthStartByContainer[containerId] = new Date(year, month + dir, 1);
      }
      renderAppointmentsMonth(containerId);
    });
  });
  wrap.querySelectorAll('.month-cell').forEach((cell) => {
    cell.addEventListener('click', (e) => {
      const date = cell.getAttribute('data-date');
      const chip = e.target.closest('.month-chip');
      const list = byDate[date] || [];
      if (!list.length) return;
      if (chip && !mobile) {
        const apt = list.find((a) => String(a.id) === chip.getAttribute('data-apt-ref'));
        if (apt && apt.kind !== 'off_day') { openAppointmentDetail(apt); return; }
      }
      openMonthDaySheet(date, list);
    });
  });
}

function refreshMonthViewsIfVisible() {
  [['appointments-month-view', 'all-appointments-month'],
   ['all-appointments-month-view', 'all-appointments-month-container']].forEach(([viewId, containerId]) => {
    const view = $(viewId);
    if (view && view.style.display !== 'none') renderAppointmentsMonth(containerId);
  });
}

function closeAppointmentDetail() {
  const overlay = $('apt-detail-overlay');
  if (overlay) overlay.style.display = 'none';
  document.body.classList.remove('manual-appt-modal-open');
}

function showAppointmentDetailOverlay(title, html) {
  const overlay = $('apt-detail-overlay');
  if (!overlay) return null;
  $('apt-detail-title').textContent = title;
  const body = $('apt-detail-body');
  body.innerHTML = html;
  overlay.style.display = 'flex';
  body.scrollTop = 0;
  return body;
}

function openAppointmentDetail(a) {
  const dateLabel = formatDateParts(a.date).label;
  const body = showAppointmentDetailOverlay(`${dateLabel} · ${timeRangeLabel(a)}`, appointmentCardHtml(a));
  if (!body) return;
  const done = async () => { closeAppointmentDetail(); await reloadActiveAdminAppointments(); };
  bindAppointmentStatusControls(body, done);
  body.querySelectorAll('.apt-edit-btn').forEach((btn) => btn.addEventListener('click', closeAppointmentDetail));
}

function openMonthDaySheet(date, list) {
  const { label, dayName } = formatDateParts(date);
  const rows = list.map((a) => {
    const isOff = a.kind === 'off_day';
    const hex = isOff ? '#616161' : (a.staff?.color_hex || '#616161');
    const name = isOff ? a._offLabel : customerDisplayName(a.customer);
    const mark = { completed: '✓ ', pending: '⏳ ', cancelled: '✕ ' }[a.status] || '';
    return `<button type="button" class="day-sheet-row" data-apt-ref="${escapeHtml(String(a.id))}" ${isOff ? 'disabled' : ''}>
      <span class="day-sheet-dot" style="background:${escapeHtml(hex)}"></span>
      <span class="day-sheet-time">${isOff ? 'Tüm gün' : escapeHtml(timeRangeLabel(a))}</span>
      <span class="day-sheet-main"><strong>${mark}${escapeHtml(name)}</strong>${isOff ? '' : `<small>${escapeHtml(a.staff?.name || '')} · ${a.duration_minutes || 30} dk</small>`}</span>
    </button>`;
  }).join('');
  const body = showAppointmentDetailOverlay(`${label} ${dayName} · ${list.length} kayıt`, `<div class="day-sheet">${rows}</div>`);
  if (!body) return;
  body.querySelectorAll('.day-sheet-row:not([disabled])').forEach((row) => {
    row.addEventListener('click', () => {
      const apt = list.find((a) => String(a.id) === row.getAttribute('data-apt-ref'));
      if (apt) openAppointmentDetail(apt);
    });
  });
}

function setupViewToggle(listBtnId, tableBtnId, listViewId, tableViewId, tableContainerId, monthBtnId, monthViewId, monthContainerId) {
  const listBtn   = $(listBtnId);
  const tableBtn  = $(tableBtnId);
  const listView  = $(listViewId);
  const tableView = $(tableViewId);
  const monthBtn  = monthBtnId ? $(monthBtnId) : null;
  const monthView = monthViewId ? $(monthViewId) : null;
  if (!listBtn || !tableBtn) return;
  const showOnly = (active) => {
    [[listBtn, listView, 'list'], [tableBtn, tableView, 'table'], [monthBtn, monthView, 'month']].forEach(([btn, view, key]) => {
      if (btn) btn.classList.toggle('active', key === active);
      if (view) view.style.display = key === active ? 'block' : 'none';
    });
  };

  listBtn.addEventListener('click', () => showOnly('list'));

  if (monthBtn) {
    monthBtn.addEventListener('click', () => {
      showOnly('month');
      renderAppointmentsMonth(monthContainerId);
    });
  }

  tableBtn.addEventListener('click', () => {
    showOnly('table');
    // İlk kez tablo açılıyorsa render et
    const data = tableContainerId === 'all-appointments-table' ? _appointmentsData : _allAppointmentsData;
    void renderAppointmentsTable(data, tableContainerId);
  });
}

async function loadAllAppointments() {
  showSection('all-appointments');
  await populateStaffFilter('all-appointments-staff-filter');
  delete _tableWeekStartByContainer['all-appointments-table-container'];
  const container = $('all-appointments-container');
  if (container) container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';

  const staffFilter = $('all-appointments-staff-filter')?.value || '';
  const startDate   = $('all-appointments-start-date')?.value || '';
  const endDate     = $('all-appointments-end-date')?.value || '';

  const qs = new URLSearchParams();
  qs.set('scope', 'all'); // Tüm Randevular: super_admin tüm personeli görür
  if (staffFilter) qs.set('staff_id', staffFilter);
  if (startDate)   qs.set('start_date', startDate);
  if (endDate)     qs.set('end_date', endDate);
  qs.set('exclude_completed', 'true'); // Tamamlananlar Geçmiş Randevular'a taşındı

  const { ok, data } = await apiCall(`/admin/appointments?${qs.toString()}`, { method: 'GET' });
  if (!ok || !data.success) {
    if (container) container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  _allAppointmentsData = data.appointments || [];
  _allAppointmentsOffDays = data.time_offs || [];
  renderAppointmentsGrouped('all-appointments-container', _allAppointmentsData);

  // Tabloyu liste ile senkronla: randevuların olduğu haftaya konumlan
  setWeekStart('all-appointments-table-container', pickRelevantWeekStart([
    ..._allAppointmentsData,
    ..._allAppointmentsOffDays,
  ]));

  const tableView = $('all-appointments-table-view');
  if (tableView && tableView.style.display !== 'none') {
    void renderAppointmentsTable(_allAppointmentsData, 'all-appointments-table-container');
  }
  refreshMonthViewsIfVisible();
}

async function populateStaffFilter(selectId) {
  const sel = $(selectId);
  if (!sel || sel.options.length > 1) return; // already populated
  const { ok, data } = await apiCall('/admin/staff', { method: 'GET' });
  if (!ok || !data.success) return;
  (data.staff || []).filter((s) => isBookableStaffRole(s.role)).forEach((s) => {
    const opt = document.createElement('option');
    opt.value = s.id;
    opt.textContent = s.name;
    sel.appendChild(opt);
  });
}

async function loadPastAppointments() {
  showSection('past-appointments');
  populateStaffFilter('past-appointments-staff-filter');
  const container = $('past-appointments-container');
  if (container) container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';

  const staffFilter = $('past-appointments-staff-filter')?.value || '';
  const startDate   = $('past-appointments-start-date')?.value || '';
  const endDate     = $('past-appointments-end-date')?.value || '';

  const qs = new URLSearchParams();
  qs.set('scope', 'all'); // Geçmiş Randevular: super_admin tüm personeli görür
  qs.set('status', 'completed');
  if (staffFilter) qs.set('staff_id', staffFilter);
  if (startDate)   qs.set('start_date', startDate);
  if (endDate)     qs.set('end_date', endDate);

  const { ok, data } = await apiCall(`/admin/appointments?${qs.toString()}`, { method: 'GET' });
  if (!ok || !data.success) {
    if (container) container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  renderPastAppointments('past-appointments-container', data.appointments || []);
}

function renderPastAppointments(containerId, items) {
  const container = $(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = '<p class="empty-message">Tamamlanan randevu yok</p>';
    return;
  }
  container.innerHTML = items.map((a) => {
    const customer = customerDisplayName(a.customer);
    const artist   = a.staff?.name || '-';
    const tr       = a.tattoo_request || {};
    const price    = parseFloat(a.price || 0);
    const priceRow = price > 0
      ? `<div class="apt-detail-row">
           <span class="apt-detail-icon"><i class="fas fa-tag"></i></span>
           <span class="apt-detail-label">Fiyat:</span>
           <span class="apt-detail-value" style="color:var(--accent);font-weight:400;">${price.toLocaleString('tr-TR', { minimumFractionDigits: 2 })} ₺</span>
         </div>`
      : '';
    return `
      <div class="appointment-card status-completed">
        <div class="apt-card-top">
          <div class="apt-datetime">
            <div class="appointment-date"><i class="fas fa-calendar-alt"></i> ${escapeHtml(a.date)}</div>
            <div class="appointment-time"><i class="fas fa-clock"></i> ${escapeHtml(a.time)}</div>
          </div>
          <div class="apt-card-badges">
            ${appointmentSourceBadgeHtml(a.source)}
            ${tr.body_area === 'Ön görüşme' ? '<span class="status-badge preconsult"><i class="fas fa-comments"></i> Ön Görüşme</span>' : ''}
            <span class="status-badge completed">${escapeHtml(statusText('completed'))}</span>
          </div>
        </div>
        <div class="apt-card-body">
          <div class="apt-detail-row">
            <span class="apt-detail-icon"><i class="fas fa-user"></i></span>
            <span class="apt-detail-label">Müşteri:</span>
            <span class="apt-detail-value">${escapeHtml(customer)}</span>
          </div>
          <div class="apt-detail-row">
            <span class="apt-detail-icon"><i class="fas fa-paint-brush"></i></span>
            <span class="apt-detail-label">Sanatçı:</span>
            <span class="apt-detail-value">${escapeHtml(artist)}</span>
          </div>
          <div class="apt-detail-row">
            <span class="apt-detail-icon"><i class="fas fa-clock"></i></span>
            <span class="apt-detail-label">Süre:</span>
            <span class="apt-detail-value">${a.duration_minutes || 30} dk</span>
          </div>
          ${tr.body_area && tr.body_area !== 'Ön görüşme' ? `<div class="apt-detail-row">
            <span class="apt-detail-icon"><i class="fas fa-map-marker-alt"></i></span>
            <span class="apt-detail-label">Bölge:</span>
            <span class="apt-detail-value">${escapeHtml(tr.body_area)}</span>
          </div>` : ''}
          ${tr.size ? `<div class="apt-detail-row">
            <span class="apt-detail-icon"><i class="fas fa-ruler-combined"></i></span>
            <span class="apt-detail-label">Boyut:</span>
            <span class="apt-detail-value">${escapeHtml(tr.size)}</span>
          </div>` : ''}
          ${priceRow}
        </div>
      </div>
    `;
  }).join('');
}

async function loadPending() {
  const container = $('pending-appointments');
  if (!container) return;
  container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';
  const { ok, data } = await apiCall('/admin/appointments?status=pending', { method: 'GET' });
  if (!ok || !data.success) {
    container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  renderAppointments('pending-appointments', data.appointments || []);
}

async function loadSchedule() {
  if (!canAccessIncome()) return;
  const toContainer = $('time-off-list');
  if (toContainer) toContainer.innerHTML = '<p class="empty-message">Yükleniyor...</p>';

  const to = await apiCall('/admin/time-off', { method: 'GET' });
  if (!to.ok || !to.data.success) {
    if (toContainer) toContainer.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(to.data.message || 'Yüklenemedi')}</p>`;
  } else {
    renderTimeOff(to.data.time_offs || to.data.time_off || []);
  }
}

function renderTimeOff(items, { containerId = 'time-off-list', deleteUrlFor } = {}) {
  const container = $(containerId);
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = '<p class="empty-message">Off Day yok</p>';
    return;
  }
  container.innerHTML = items
    .map((t) => {
      const hours = t.end_time
        ? `${escapeHtml(t.start_time)} – ${escapeHtml(t.end_time)}`
        : escapeHtml(t.start_time || 'Tüm gün');
      return `
        <div class="appointment-card time-off-card status-cancelled">
          <div class="apt-card-top">
            <div class="apt-datetime">
              <div class="appointment-date"><i class="fas fa-calendar-alt"></i> ${escapeHtml(t.date)}</div>
              <div class="appointment-time"><i class="fas fa-clock"></i> ${hours}</div>
            </div>
            <button class="filter-btn secondary" type="button" data-timeoff-del="${t.id}"><i class="fas fa-trash"></i> Sil</button>
          </div>
          <div class="apt-card-body">
            <div class="apt-detail-row">
              <span class="apt-detail-icon"><i class="fas fa-note-sticky"></i></span>
              <span class="apt-detail-label">Açıklama:</span>
              <span class="apt-detail-value">${escapeHtml(t.reason || '—')}</span>
            </div>
          </div>
        </div>
      `;
    })
    .join('');

  container.querySelectorAll('button[data-timeoff-del]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const confirmed = await customConfirm(
        'Off Day silinsin mi?',
        'Bu izin/kapalı gün bloğunu silmek istediğinizden emin misiniz? Google Takvim ile senkronize olduğu için gün tekrar rezervasyona açılır.',
      );
      if (!confirmed) return;
      const id = btn.getAttribute('data-timeoff-del');
      const url = deleteUrlFor ? deleteUrlFor(id) : `/admin/time-off/${id}`;
      const { ok, data } = await apiCall(url, { method: 'DELETE' });
      if (!ok || !data.success) {
        showToast(data.message || 'Silinemedi', 'error');
        return;
      }
      showToast('Silindi', 'success');
      if (containerId === 'staff-time-off-list') await loadStaffSchedule();
      else await loadSchedule();
    });
  });
}

function renderStaff(items) {
  const container = $('staff-list');
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = '<p class="empty-message">Personel yok</p>';
    return;
  }

  const viewerStudio = hasStudioAccess();
  const viewerIncome = canAccessIncome();

  container.innerHTML = items
    .map((s) => {
      const roleClass = s.role === 'super_admin' ? 'super_admin' : (s.role === 'tech_support' ? 'tech_support' : '');
      const canEditTarget = viewerIncome || s.role !== 'super_admin';
      const phonePretty = formatPhonePretty(s.phone);
      const colorInfo = staffColorInfo(s.calendar_color_id);
      const colorTag = colorInfo
        ? `<div class="staff-color-tag" title="Takvim rengi"><span class="color-dot" style="background:${safeHexColor(colorInfo.hex)}"></span>${escapeHtml(colorInfo.name_tr)}${
            viewerIncome && s.role === 'staff' && s.commission_percent
              ? `<span class="staff-commission-tag" title="Kazanç yüzdesi">%${escapeHtml(String(s.commission_percent))}</span>`
              : ''
          }</div>`
        : '';
      return `
        <div class="staff-card">
          <div class="staff-order-badge">#${escapeHtml(String(s.display_order ?? 0))}</div>
          <div class="staff-avatar">
            ${s.profile_photo ? `<img src="${escapeHtml(s.profile_photo)}" alt="${escapeHtml(s.name)}" />` : '<i class="fas fa-user"></i>'}
          </div>
          <div class="staff-name">${escapeHtml(s.name)}</div>
          <div class="staff-role ${roleClass}">${escapeHtml(roleLabel(s.role))}</div>
          ${colorTag}
          <div class="staff-phone"><i class="fas fa-phone"></i> ${escapeHtml(phonePretty)}</div>

          <div class="staff-order-input-group">
            <label>Sıra:</label>
            <input class="staff-order-input" type="number" min="0" value="${escapeHtml(String(s.display_order ?? 0))}" data-staff-order="${s.id}" />
          </div>

          <div class="staff-icon-actions">
            ${viewerStudio ? `
            ${viewerIncome ? `<button class="icon-btn stats" type="button" title="Kazanç Detayı" data-staff-stats="${s.id}">
              <i class="fas fa-chart-bar"></i>
            </button>` : ''}
            <button class="icon-btn schedule" type="button" title="Çalışma Saatleri" data-staff-schedule="${s.id}">
              <i class="fas fa-clock"></i>
            </button>` : ''}
            ${canEditTarget ? `<button class="icon-btn edit" type="button" title="Düzenle" data-staff-edit="${s.id}">
              <i class="fas fa-pen"></i>
            </button>
            <button class="icon-btn delete" type="button" title="Sil" data-staff-delete="${s.id}">
              <i class="fas fa-trash"></i>
            </button>` : ''}
          </div>
        </div>
      `;
    })
    .join('');

  // Auto-save order on change (no extra button)
  container.querySelectorAll('input[data-staff-order]').forEach((input) => {
    input.addEventListener('change', async () => {
      const id = input.getAttribute('data-staff-order');
      const display_order = parseInt(input.value || '0', 10);
      const { ok, data } = await apiCall(`/admin/staff/${id}/display-order`, {
        method: 'PATCH', noBusy: true,
        body: JSON.stringify({ display_order }),
      });
      if (!ok || !data.success) {
        showToast(data.message || 'Sıra kaydedilemedi', 'error');
        return;
      }
      showToast('Sıra kaydedildi', 'success');
      await loadStaff();
    });
  });

  // Edit
  container.querySelectorAll('button[data-staff-edit]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-staff-edit');
      const current = items.find((x) => String(x.id) === String(id));
      if (!current) return;
      openStaffModal({ mode: 'edit', staff: current });
    });
  });

  // Delete
  container.querySelectorAll('button[data-staff-delete]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-staff-delete');
      const confirmed = await customConfirm('Personeli Sil', 'Bu personeli silmek istediğinizden emin misiniz? Bu işlem geri alınamaz.');
      if (!confirmed) return;
      const { ok, data } = await apiCall(`/admin/staff/${id}?force=true`, { method: 'DELETE' });
      if (!ok || !data.success) {
        showToast(data.message || 'Silinemedi', 'error');
        return;
      }
      showToast('Silindi', 'success');
      await loadStaff();
    });
  });

  // Kazanç detayı (super admin)
  container.querySelectorAll('button[data-staff-stats]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-staff-stats');
      const staff = items.find((x) => String(x.id) === String(id));
      if (!staff) return;
      openStaffStatsModal(staff);
    });
  });

  container.querySelectorAll('button[data-staff-schedule]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-staff-schedule');
      const staff = items.find((x) => String(x.id) === String(id));
      if (!staff) return;
      openStaffScheduleModal(staff);
    });
  });
}

async function loadStaff() {
  const container = $('staff-list');
  if (!container) return;
  container.innerHTML = '<p class="empty-message">Yükleniyor...</p>';
  const { ok, data } = await apiCall('/admin/staff', { method: 'GET' });
  if (!ok || !data.success) {
    container.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(data.message || 'Yüklenemedi')}</p>`;
    return;
  }
  staffColorTable = data.colors || [];
  renderStaff((data.staff || []).filter((s) => isBookableStaffRole(s.role)));
}

const MASKED_MONEY = '••••• ₺';

function fmtMoney(value) {
  const n = Number(value || 0);
  return `${n.toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`;
}

let _staffStatsTargetId = null;
let _staffStatsIsOwner = false;

function populateYearSelect(selectEl, selectedYear) {
  if (!selectEl) return;
  const currentYear = new Date().getFullYear();
  selectEl.innerHTML = '';
  for (let y = currentYear; y >= currentYear - 6; y--) {
    const opt = document.createElement('option');
    opt.value = String(y);
    opt.textContent = String(y);
    selectEl.appendChild(opt);
  }
  if (selectedYear) selectEl.value = String(selectedYear);
}

function openStaffStatsModal(staff) {
  _staffStatsTargetId = staff.id;
  _staffStatsIsOwner = staff.role === 'super_admin';
  const nameEl = $('staff-stats-name');
  if (nameEl) nameEl.textContent = staff.name || 'Personel';

  const now = new Date();
  const monthSel = $('staff-stats-month');
  const yearSel = $('staff-stats-year');
  if (monthSel) monthSel.value = String(now.getMonth() + 1);
  populateYearSelect(yearSel, now.getFullYear());

  const overlay = $('staff-stats-overlay');
  overlay?.classList.toggle('is-owner-stats', _staffStatsIsOwner);
  if (overlay) overlay.style.display = 'flex';
  loadStaffStats();
}

function closeStaffStatsModal() {
  _staffStatsTargetId = null;
  _staffStatsIsOwner = false;
  const overlay = $('staff-stats-overlay');
  overlay?.classList.remove('is-owner-stats');
  if (overlay) overlay.style.display = 'none';
}

let _staffScheduleTargetId = null;

function openStaffScheduleModal(staff) {
  _staffScheduleTargetId = staff.id;
  const nameEl = $('staff-schedule-name');
  if (nameEl) nameEl.textContent = staff.name || 'Personel';
  const overlay = $('staff-schedule-overlay');
  if (overlay) overlay.style.display = 'flex';
  loadStaffSchedule();
}

function closeStaffScheduleModal() {
  _staffScheduleTargetId = null;
  const overlay = $('staff-schedule-overlay');
  if (overlay) overlay.style.display = 'none';
}

async function loadStaffSchedule() {
  if (!_staffScheduleTargetId) return;
  const toContainer = $('staff-time-off-list');
  if (toContainer) toContainer.innerHTML = '<p class="empty-message">Yükleniyor...</p>';

  const to = await apiCall(`/admin/staff/${_staffScheduleTargetId}/time-off`, { method: 'GET' });
  if (!to.ok || !to.data.success) {
    if (toContainer) toContainer.innerHTML = `<p class="empty-message">Hata: ${escapeHtml(to.data.message || 'Yüklenemedi')}</p>`;
  } else {
    renderTimeOff(to.data.time_offs || to.data.time_off || [], {
      containerId: 'staff-time-off-list',
      deleteUrlFor: (id) => `/admin/staff/${_staffScheduleTargetId}/time-off/${id}`,
    });
  }
}

let _staffStatsSeq = 0;

async function loadStaffStats() {
  if (!_staffStatsTargetId) return;

  const month = $('staff-stats-month')?.value || '';
  const year = $('staff-stats-year')?.value || '';
  const qs = new URLSearchParams();
  if (month) qs.set('month', month);
  if (year) qs.set('year', year);

  const seq = ++_staffStatsSeq;
  const targetId = _staffStatsTargetId;
  const { ok, data } = await apiCall(`/admin/staff/${targetId}/stats?${qs.toString()}`, { method: 'GET' });
  // Bu arada başka ay seçildiyse ya da pencere kapanıp başka personel açıldıysa eski cevabı yoksay.
  if (seq !== _staffStatsSeq || targetId !== _staffStatsTargetId) return;
  if (!ok || !data.success) {
    showToast(data?.message || 'İstatistikler alınamadı', 'error');
    return;
  }

  const stats = data.stats || {};
  if (data.staff?.role === 'super_admin') _staffStatsIsOwner = true;
  $('staff-stats-overlay')?.classList.toggle('is-owner-stats', _staffStatsIsOwner);

  const incomeEl = $('staff-stat-income');
  const shareEl = $('staff-stat-share');
  const customersEl = $('staff-stat-customers');
  const appointmentsEl = $('staff-stat-appointments');
  const commissionPct = Number(stats.commission_percent || 0);
  if (incomeEl) incomeEl.textContent = fmtMoney(stats.total_income);
  if (shareEl && !_staffStatsIsOwner) {
    shareEl.textContent = fmtMoney(stats.staff_share_total ?? 0);
  }
  const shareLabelEl = $('staff-stat-share-label');
  if (shareLabelEl) {
    shareLabelEl.textContent = commissionPct ? `Personel Kazancı (%${commissionPct})` : 'Personel Kazancı';
  }
  if (customersEl) customersEl.textContent = String(stats.customer_count || 0);
  if (appointmentsEl) appointmentsEl.textContent = String(stats.appointment_count || 0);

  const durEl = $('staff-duration-summary');
  if (durEl) {
    durEl.innerHTML = stats.total_duration_minutes
      ? `Toplam dövme süresi: <strong>${stats.total_duration_minutes} dk</strong>`
      : 'Bu dönemde tamamlanmış randevu yok.';
  }

  const revList = $('staff-revenue-list');
  if (revList) {
    const items = stats.completed_revenue_items || [];
    if (!items.length) {
      revList.innerHTML = '<p class="empty-message">Bu dönemde tamamlanan randevu geliri yok.</p>';
    } else {
      revList.innerHTML = items.map((item) => {
        const full = Number(item.amount || 0);
        const share = Number(item.staff_share ?? 0);
        // Randevu, tamamlandığı andaki yüzdeyle hesaplanır (yüzde sonradan değişmiş olabilir).
        const itemPct = Number(item.share_percent || commissionPct);
        const shareHtml = _staffStatsIsOwner
          ? ''
          : `<span class="adj-share">Kazanç %${itemPct}: ${fmtMoney(share)}</span>`;
        return `
        <div class="adj-row">
          <div class="adj-info">
            <div class="adj-desc">Randevu #${item.appointment_id} · ${escapeHtml(item.customer_name)}</div>
            <div class="adj-meta">${escapeHtml(item.date)} ${escapeHtml(item.time)}</div>
          </div>
          <div class="adj-right adj-right-stack">
            <span class="adj-amount" style="color:var(--success, #4caf50);">${_staffStatsIsOwner ? fmtMoney(full) : `Tam ${fmtMoney(full)}`}</span>
            ${shareHtml}
          </div>
        </div>
      `;
      }).join('');
    }
  }
}

// Ay/yıl hızlı art arda değişirse yalnızca SON isteğin cevabı ekrana yazılır.
let _incomeReportSeq = 0;

async function loadIncomeReport() {
  if (!canViewIncomeReport()) {
    showToast('Bu rapora erişim yetkiniz yok', 'error');
    return;
  }

  const month = $('report-month')?.value || '';
  const year  = $('report-year')?.value  || '';
  const qs    = new URLSearchParams();
  if (month) qs.set('month', month);
  if (year)  qs.set('year',  year);

  const seq = ++_incomeReportSeq;
  const { ok, data } = await apiCall(`/admin/reports/income?${qs.toString()}`, { method: 'GET' });
  if (seq !== _incomeReportSeq) return;
  if (!ok || !data.success) {
    showToast(data?.message || 'Rapor alınamadı', 'error');
    return;
  }

  // Teknik destek: tutarlar null gelir, ekleme/silme gizli
  const masked = !!data.masked;
  const money = (v) => (masked ? MASKED_MONEY : fmtMoney(v));
  const addAdjBtn = $('add-adjustment-btn');
  if (addAdjBtn) addAdjBtn.style.display = masked ? 'none' : '';
  $('section-reports')?.classList.toggle('income-masked', masked);

  // Özet kartları
  const totalEl = $('report-total-income');
  const aptIncomeEl = $('report-appointment-income');
  const countEl = $('report-appointment-count');
  if (totalEl) totalEl.textContent = money(data.total_income);
  if (aptIncomeEl) aptIncomeEl.textContent = money(data.appointment_income);
  if (countEl) countEl.textContent = String(data.appointment_count || 0);

  const sb = $('service-breakdown');
  if (sb) {
    const durText = data.total_duration_minutes
      ? `Toplam dövme süresi: <strong>${data.total_duration_minutes} dk</strong>`
      : 'Bu dönemde tamamlanmış randevu yok.';
    const manualExtra = (masked ? (data.manual_adjustments || []).length : data.manual_adjustments_total)
      ? `<br>Manuel ayarlamalar (net): <strong>${money(data.manual_adjustments_total)}</strong>`
      : '';
    sb.innerHTML = `<p class="empty-message" style="text-align:left;">${durText}${manualExtra}</p>`;
  }

  // Personel gelirleri: brüt, toplam içindeki oran, personel kazancı, stüdyo payı
  const staffBox = $('staff-breakdown');
  const staffSum = $('staff-breakdown-summary');
  if (staffBox) {
    const rows = data.staff_breakdown || [];
    if (!rows.length) {
      staffBox.innerHTML = '<p class="empty-message">Bu dönemde tamamlanan randevu yok.</p>';
    } else {
      // Tablo: personel, yaptığı toplam iş, pay yüzdesi, personele düşen tutar.
      // Stüdyo sahibine pay uygulanmaz: işin tamamı ona kalır.
      const body = rows.map((s) => {
        const owner = s.role === 'super_admin';
        const applied = s.applied_percents || [];
        const pct = owner ? 'Sahip'
          : masked ? '%••'
          : applied.length ? applied.map((p) => `%${p}`).join(' / ')
          : `%${s.commission_percent}`;
        return `
          <tr>
            <td>${escapeHtml(s.name || '')}<small>${s.appointment_count} randevu</small></td>
            <td class="num">${money(s.income)}</td>
            <td class="num">${pct}</td>
            <td class="num">${money(owner ? s.income : s.staff_share)}</td>
          </tr>
        `;
      }).join('');
      staffBox.innerHTML = `
        <table class="staff-earn-table">
          <thead><tr><th>Personel</th><th class="num">Toplam Kazanç</th><th class="num">Pay</th><th class="num">Personele Düşen</th></tr></thead>
          <tbody>${body}</tbody>
        </table>
      `;
    }
  }
  if (staffSum) {
    staffSum.style.display = (data.staff_breakdown || []).length ? '' : 'none';
    if ($('staff-payout-total')) $('staff-payout-total').textContent = money(data.staff_payout_total);
    if ($('studio-net-income')) $('studio-net-income').textContent = money(data.studio_net_income);
  }

  const revList = $('completed-revenue-list');
  if (revList) {
    const items = data.completed_revenue_items || [];
    if (!items.length) {
      revList.innerHTML = '<p class="empty-message">Bu dönemde tamamlanan randevu geliri yok.</p>';
    } else {
      revList.innerHTML = items.map((item) => `
        <div class="adj-row">
          <div class="adj-info">
            <div class="adj-desc">Randevu #${item.appointment_id} · ${escapeHtml(item.customer_name)}</div>
            <div class="adj-meta">${escapeHtml(item.date)} ${escapeHtml(item.time)} · ${escapeHtml(item.staff_name || '')}</div>
          </div>
          <div class="adj-right">
            <span class="adj-amount" style="color:var(--success, #4caf50);">+${money(item.amount)}</span>
          </div>
        </div>
      `).join('');
    }
  }

  // Günlük trend (₺)
  const dt   = $('daily-trend');
  if (dt) {
    const rows = data.daily_trend || [];
    if (!rows.length) {
      dt.innerHTML = '<p class="empty-message">Bu dönemde veri yok.</p>';
    } else {
      dt.innerHTML = rows.map((r) => `
        <div class="trend-row">
          <span class="trend-date">${escapeHtml(r.date)}</span>
          <span class="trend-details">
            <span><i class="fas fa-calendar-check"></i> ${r.count} randevu</span>
            <span><i class="fas fa-money-bill-wave"></i> ${money(r.income)}</span>
          </span>
        </div>
      `).join('');
    }
  }

  // Manuel ayarlamalar
  const adjList  = $('adjustments-list');
  const adjTotal = $('adjustments-total');
  const sumBox   = document.querySelector('.adjustments-summary');
  if (adjList) {
    const items = data.manual_adjustments || [];
    if (!items.length) {
      adjList.innerHTML = '<p class="empty-message">Bu dönemde ayarlama yok.</p>';
    } else {
      adjList.innerHTML = items.map((a) => {
        const isIncome = a.type === 'income';
        const sign     = isIncome ? '+' : '-';
        const color    = isIncome ? 'var(--success, #4caf50)' : '#e53935';
        return `
          <div class="adj-row">
            <div class="adj-info">
              <div class="adj-desc">${escapeHtml(a.description)}</div>
              <div class="adj-meta">${escapeHtml(a.date)} · ${escapeHtml(a.created_by_name || 'Admin')}</div>
            </div>
            <div class="adj-right">
              <span class="adj-amount" style="color:${color};">${sign}${money(a.amount)}</span>
              ${masked ? '' : `<button class="icon-btn delete-adj-btn" data-id="${a.id}" title="Sil">
                <i class="fas fa-trash"></i>
              </button>`}
            </div>
          </div>
        `;
      }).join('');
      // Silme butonları
      adjList.querySelectorAll('.delete-adj-btn').forEach(btn => {
        btn.addEventListener('click', () => deleteAdjustment(Number(btn.dataset.id)));
      });
    }
  }
  if (adjTotal) adjTotal.textContent = money(data.manual_adjustments_total);
  if (sumBox)   sumBox.style.display = 'block';
}

async function deleteAdjustment(id) {
  const confirmed = await customConfirm('Bu ayarlamayı silmek istiyor musunuz?');
  if (!confirmed) return;
  const { ok, data } = await apiCall(`/admin/income-adjustments/${id}`, { method: 'DELETE' });
  if (ok && data.success) {
    showToast('Ayarlama silindi', 'success');
    loadIncomeReport();
  } else {
    showToast(data?.message || 'Silinemedi', 'error');
  }
}

async function submitAdjustment() {
  const amount      = $('adjustment-amount')?.value?.trim();
  const adjType     = $('adjustment-type')?.value || 'income';
  const description = $('adjustment-description')?.value?.trim();
  const adjDate     = $('adjustment-date')?.value || todayLocalDateStr();

  if (!amount || isNaN(Number(amount)) || Number(amount) <= 0) {
    showToast('Geçerli bir tutar girin', 'error'); return;
  }
  if (!description) {
    showToast('Açıklama zorunlu', 'error'); return;
  }

  const { ok, data } = await apiCall('/admin/income-adjustments', {
    method: 'POST',
    body: JSON.stringify({ amount: Number(amount), type: adjType, description, date: adjDate }),
  });
  if (ok && data.success) {
    showToast('Ayarlama eklendi', 'success');
    // Formu sıfırla
    if ($('adjustment-amount'))      $('adjustment-amount').value = '';
    if ($('adjustment-description')) $('adjustment-description').value = '';
    loadIncomeReport();
  } else {
    showToast(data?.message || 'Eklenemedi', 'error');
  }
}

document.addEventListener('DOMContentLoaded', async () => {
  // Populate report year options dynamically (current year down to -6 years)
  populateYearSelect($('report-year'), new Date().getFullYear());
  populateYearSelect($('staff-stats-year'), new Date().getFullYear());

  // Login form
  initRememberMeToggle();
  $('login-form')?.addEventListener('submit', handleAdminLoginSubmit);
  ['login-phone', 'login-password'].forEach((id) => {
    $(id)?.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      const form = $('login-form');
      if (form?.requestSubmit) form.requestSubmit();
      else handleAdminLoginSubmit(e);
    });
  });

  $('logout-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    logout();
  });

  // Profil / şifre değiştir
  $('profile-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeSidebarIfOpen();
    openProfileModal();
  });
  $('close-profile-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeProfileModal();
  });
  $('profile-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('profile-overlay')) closeProfileModal();
  });
  $('change-password-form')?.addEventListener('submit', submitChangePassword);
  $('instagram-profile-form')?.addEventListener('submit', submitInstagramProfile);

  // Staff modal close
  $('close-staff-modal-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeStaffModal();
  });
  $('staff-modal-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('staff-modal-overlay')) closeStaffModal();
  });

  $('staff-photo-select-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    $('staff-photo-input')?.click();
  });
  $('staff-photo-input')?.addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    if (file) setStaffPhotoFromFile(file);
  });
  $('staff-photo-remove-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    staffPhotoData = null;
    staffPhotoChanged = true;
    resetStaffPhotoPreview(null);
  });

  $('staff-role-select')?.addEventListener('change', () => {
    if ($('staff-role')) $('staff-role').value = staffFormRole();
    updateStaffFormRoleFields();
  });
  document.querySelectorAll('#staff-commission-buttons .percent-btn').forEach((btn) => {
    btn.addEventListener('click', () => setStaffCommissionValue(btn.getAttribute('data-percent')));
  });

  // Staff modal submit
  $('staff-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    $('staff-error').textContent = '';

    const name = ($('staff-name').value || '').trim();
    const phone = parseTrMobile($('staff-phone').value);
    const password = ($('staff-password').value || '').trim();
  const role = (($('staff-role-select')?.value) || $('staff-role').value || 'staff').trim();
  $('staff-role').value = role;

    if (!name || !phone) {
      $('staff-error').textContent = 'Ad ve geçerli cep telefonu gerekli (5XX XXX XX XX)';
      return;
    }

    const payload = { name, phone, role, instagram_url: ($('staff-instagram-url')?.value || '').trim() };
    payload.calendar_aliases = ($('staff-calendar-aliases')?.value || '').trim();
    if (role !== 'tech_support' && $('staff-color-id')?.value) {
      payload.calendar_color_id = $('staff-color-id').value;
    }
    if (role === 'staff' && canAccessIncome() && $('staff-commission')?.value) {
      payload.commission_percent = parseInt($('staff-commission').value, 10);
    }
    if (password) payload.password = password;
    if (staffModalState.mode === 'create' && staffPhotoData) {
      payload.profile_photo = staffPhotoData;
    }
    if (staffModalState.mode === 'edit' && staffPhotoChanged) {
      payload.profile_photo = staffPhotoData ?? null;
    }

    if (staffModalState.mode === 'create' && !password) {
      $('staff-error').textContent = 'Yeni personel için şifre gerekli';
      return;
    }

    const endpoint =
      staffModalState.mode === 'edit'
        ? `/admin/staff/${encodeURIComponent(String(staffModalState.staffId))}`
        : '/admin/staff';

    const method = staffModalState.mode === 'edit' ? 'PUT' : 'POST';

    let { ok, data } = await apiCall(endpoint, {
      method,
      body: JSON.stringify(payload),
    });

    // Seçilen renk başka personelde kullanılıyorsa: onay iste, onaylanırsa yine de kaydet.
    if (!ok && data?.code === 'color_in_use') {
      const accepted = await customConfirm(
        'Renk kullanımda',
        `${data.message} Takvimde ayırt etmek zorlaşabilir. Yine de bu rengi vermek istiyor musunuz?`
      );
      if (!accepted) return;
      ({ ok, data } = await apiCall(endpoint, {
        method,
        body: JSON.stringify({ ...payload, allow_duplicate_color: true }),
      }));
    }

    if (!ok || !data.success) {
      $('staff-error').textContent = data.message || 'İşlem başarısız';
      return;
    }

    // If user edited their own profile, update sidebar + localStorage
    try {
      const adminStaff = getAdminStaff();
      if (
        staffModalState.mode === 'edit' &&
        adminStaff &&
        (
          (adminStaff.id !== undefined && String(adminStaff.id) === String(staffModalState.staffId)) ||
          (normalizePhone10(adminStaff.phone) && normalizePhone10(adminStaff.phone) === normalizePhone10(phone))
        )
      ) {
        updateSidebarStaffInfo({ name, phone, role });
      }
    } catch {}

    showToast(staffModalState.mode === 'edit' ? 'Personel güncellendi' : 'Personel eklendi', 'success');
    closeStaffModal();
    await loadStaff();
  });

  // Dashboard shortcut (logo click etc.)
  document.querySelector('.nav-item[data-page="dashboard"]')?.addEventListener('click', async (e) => {
    e.preventDefault();
    await loadDashboard();
  });

  // Filters
  $('filter-btn')?.addEventListener('click', async (e) => {
    e.preventDefault();
    await loadAppointments();
  });
  $('clear-filter-btn')?.addEventListener('click', async (e) => {
    e.preventDefault();
    if ($('filter-status')) $('filter-status').value = '';
    if ($('appointments-start-date')) $('appointments-start-date').value = '';
    if ($('appointments-end-date')) $('appointments-end-date').value = '';
    await loadAppointments();
  });

  // Staff stats modal
  $('close-staff-stats-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeStaffStatsModal();
  });
  $('staff-stats-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('staff-stats-overlay')) closeStaffStatsModal();
  });
  ['staff-stats-month', 'staff-stats-year'].forEach((id) => {
    $(id)?.addEventListener('change', () => loadStaffStats());
  });
  $('load-staff-stats-btn')?.addEventListener('click', async (e) => {
    e.preventDefault();
    await loadStaffStats();
  });

  $('close-staff-schedule-btn')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeStaffScheduleModal();
  });
  $('staff-schedule-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('staff-schedule-overlay')) closeStaffScheduleModal();
  });
  $('add-staff-time-off-btn')?.addEventListener('click', async () => {
    if (!_staffScheduleTargetId) return;
    const timeOffData = await openTimeOffFormModal();
    if (!timeOffData) return;
    const { ok, data } = await apiCall(`/admin/staff/${_staffScheduleTargetId}/time-off`, {
      method: 'POST',
      body: JSON.stringify(timeOffData),
    });
    if (!ok || !data.success) {
      showToast(data.message || 'Eklenemedi', 'error');
      return;
    }
    showToast(data.message || 'Off Day eklendi', 'success');
    await loadStaffSchedule();
  });

  // Reports: ay ya da yıl seçilince rapor kendiliğinden yüklenir ("Yenile" düğmesine gerek yok)
  ['report-month', 'report-year'].forEach((id) => {
    $(id)?.addEventListener('change', () => loadIncomeReport());
  });
  $('load-report-btn')?.addEventListener('click', async (e) => {
    e.preventDefault();
    const now = new Date();
    const monthSel = $('report-month');
    const yearSel  = $('report-year');
    if (monthSel && !monthSel.value) monthSel.value = String(now.getMonth() + 1);
    if (yearSel  && !yearSel.value)  yearSel.value  = String(now.getFullYear());
    await loadIncomeReport();
  });

  // Manuel ayarlama ekle — modal aç
  $('add-adjustment-btn')?.addEventListener('click', () => {
    // Bugünün tarihini otomatik set et
    const dateInput = $('adjustment-date');
    if (dateInput && !dateInput.value) {
      dateInput.value = todayLocalDateStr();
    }
    const overlay = $('adjustment-modal-overlay');
    if (overlay) overlay.style.display = 'flex';
  });

  $('close-adjustment-modal-btn')?.addEventListener('click', () => {
    const overlay = $('adjustment-modal-overlay');
    if (overlay) overlay.style.display = 'none';
  });

  $('adjustment-modal-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('adjustment-modal-overlay')) {
      $('adjustment-modal-overlay').style.display = 'none';
    }
  });

  // Adjustment form submit
  $('adjustment-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    await submitAdjustment();
    $('adjustment-modal-overlay').style.display = 'none';
  });

  // Off Day
  $('add-time-off-btn')?.addEventListener('click', async () => {
    const timeOffData = await openTimeOffFormModal();
    if (!timeOffData) return;
    const { ok, data } = await apiCall('/admin/time-off', {
      method: 'POST',
      body: JSON.stringify(timeOffData),
    });
    if (!ok || !data.success) {
      showToast(data.message || 'Eklenemedi', 'error');
      return;
    }
    showToast(data.message || 'Off Day eklendi', 'success');
    await loadSchedule();
  });

  // Add staff (super admin)
  $('add-staff-btn')?.addEventListener('click', async () => {
    openStaffModal({ mode: 'create' });
  });

  // Nav
  $('open-manual-appointment-btn-dash')?.addEventListener('click', openManualAppointmentModal);
  $('open-manual-appointment-btn-appt')?.addEventListener('click', openManualAppointmentModal);
  $('nav-manual-appointment')?.addEventListener('click', (e) => {
    e.preventDefault();
    closeSidebarIfOpen();
    document.querySelectorAll('.nav-item').forEach((i) => i.classList.remove('active'));
    e.currentTarget.classList.add('active');
    openManualAppointmentModal();
  });
  $('close-manual-appointment-btn')?.addEventListener('click', closeManualAppointmentModal);
  $('cancel-manual-appointment-btn')?.addEventListener('click', closeManualAppointmentModal);
  $('manual-appt-success-ok-btn')?.addEventListener('click', () => {
    const overlay = $('manual-appt-success-overlay');
    if (overlay) overlay.style.display = 'none';
  });
  $('manual-appointment-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('manual-appointment-overlay')) closeManualAppointmentModal();
  });
  $('manual-appointment-form')?.addEventListener('submit', submitManualAppointment);
  $('manual-appt-phone')?.addEventListener('input', scheduleManualApptCustomerLookup);
  $('manual-appt-instagram')?.addEventListener('input', () => {
    clearTimeout(_manualApptLookupTimer);
    _manualApptLookupTimer = setTimeout(() => { lookupManualApptByInstagram().catch(() => {}); }, 250);
  });
  $('manual-appt-phone')?.addEventListener('focus', () => {
    hideManualApptSuggestBox('manual-appt-name-suggest');
    if (apptPhoneField('manual-appt-phone').value().national.length >= 3) {
      scheduleManualApptCustomerLookup();
    }
  });
  $('manual-appt-name')?.addEventListener('focus', () => scheduleManualApptNameLookup(true));
  $('manual-appt-name')?.addEventListener('click', () => scheduleManualApptNameLookup(true));
  $('manual-appt-name')?.addEventListener('input', () => scheduleManualApptNameLookup(false));
  document.addEventListener('click', (e) => {
    const phoneGroup = document.querySelector('.manual-appt-phone-wrap')?.closest('.form-group');
    const nameGroup = document.querySelector('.manual-appt-name-wrap')?.closest('.form-group');
    if (phoneGroup && !phoneGroup.contains(e.target)) hideManualApptSuggestBox('manual-appt-customer-suggest');
    if (nameGroup && !nameGroup.contains(e.target)) hideManualApptSuggestBox('manual-appt-name-suggest');
  });
  ['manual-appt-name', 'manual-appt-surname'].forEach((id) => {
    $(id)?.addEventListener('blur', (e) => {
      e.target.value = formatPersonName(e.target.value);
    });
  });
  $('manual-appt-date-btn')?.addEventListener('click', () => manualApptDatePicker?.open());
  // Süre yazılırken (input) kısa gecikmeyle yüklenir; alandan çıkınca (change)
  // aynı değer zaten yüklüyse loadManualAppointmentTimeSlots hiçbir şey yapmaz.
  $('manual-appt-duration')?.addEventListener('input', scheduleManualApptSlotsReload);
  $('manual-appt-duration')?.addEventListener('change', () => loadManualAppointmentTimeSlots());
  $('manual-appt-staff')?.addEventListener('change', () => loadManualAppointmentTimeSlots());
  $('manual-appt-time')?.addEventListener('change', syncManualApptPastNotice);

  // Randevu düzenleme modalı
  apptPhoneField('edit-appt-phone');
  $('close-edit-appointment-btn')?.addEventListener('click', closeEditAppointmentModal);
  $('cancel-edit-appointment-btn')?.addEventListener('click', closeEditAppointmentModal);
  $('edit-appointment-overlay')?.addEventListener('click', (e) => {
    if (e.target === $('edit-appointment-overlay')) closeEditAppointmentModal();
  });
  $('edit-appointment-form')?.addEventListener('submit', submitEditAppointment);
  $('edit-appt-date-btn')?.addEventListener('click', () => editApptDatePicker?.open());
  ['edit-appt-duration', 'edit-appt-staff'].forEach((id) => {
    $(id)?.addEventListener('change', () => loadEditApptTimeSlots($('edit-appt-time')?.value));
  });
  ['edit-appt-name', 'edit-appt-surname'].forEach((id) => {
    $(id)?.addEventListener('blur', (e) => {
      e.target.value = formatPersonName(e.target.value);
    });
  });

  document.querySelectorAll('.nav-item').forEach((item) => {
    if (item.id === 'nav-manual-appointment') return;
    item.addEventListener('click', async (e) => {
      e.preventDefault();
      // Mobilde menüden bir sekmeye geçilince yan menü kendiliğinden kapanır.
      closeSidebarIfOpen();
      const page = item.getAttribute('data-page');
      showSection(page);
      await loadPageData(page);
    });
  });

  $('save-wapio-settings-btn')?.addEventListener('click', saveWapioSettings);
  $('welcome-message-save-btn')?.addEventListener('click', saveWelcomeMessageSettings);
  $('welcome-message-reset-btn')?.addEventListener('click', resetWelcomeMessageEditor);
  $('welcome-message-editor')?.addEventListener('input', refreshWelcomeMessagePreview);
  $('welcome-message-editor')?.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      saveWelcomeMessageSettings();
    }
  });
  $('welcome-field-chips')?.addEventListener('click', (e) => {
    const chip = e.target.closest('[data-token]');
    if (!chip) return;
    insertWelcomeField(chip.getAttribute('data-token'));
  });
  $('welcome-format-bold')?.addEventListener('click', () => wrapWelcomeSelection('*', '*'));
  $('welcome-format-italic')?.addEventListener('click', () => wrapWelcomeSelection('_', '_'));
  $('msg-welcome-enabled')?.addEventListener('change', () => persistWelcomeMessageEnabled($('msg-welcome-enabled')));
  document.querySelectorAll('[data-go-page]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
      const page = el.getAttribute('data-go-page');
      document.querySelector(`.nav-item[data-page="${page}"]`)?.click();
    });
  });
  $('gcal-save-btn')?.addEventListener('click', saveGoogleCalendarSettings);
  $('gcal-test-btn')?.addEventListener('click', testGoogleCalendarSettings);
  $('gcal-copy-email-btn')?.addEventListener('click', copyGcalServiceEmail);
  $('gcal-calendar-select')?.addEventListener('change', (e) => {
    const val = (e.target.value || '').trim();
    if (val && $('gcal-calendar-id')) $('gcal-calendar-id').value = val;
  });
  $('wapio-welcome-enabled')?.addEventListener('change', () => persistWelcomeMessageEnabled($('wapio-welcome-enabled')));
  $('wapio-otp-keyboard-enabled')?.addEventListener('change', async () => {
    const enabled = !!$('wapio-otp-keyboard-enabled')?.checked;
    const { ok, data } = await apiCall('/admin/evolution-settings', {
      method: 'PUT',
      body: JSON.stringify({ otp_keyboard_hint_enabled: enabled }),
    });
    const saved =
      ok && data.success && data.settings?.otp_keyboard_hint_enabled !== undefined
        ? !!data.settings.otp_keyboard_hint_enabled
        : enabled;
    if (ok && data.success) {
      if ($('wapio-otp-keyboard-enabled')) $('wapio-otp-keyboard-enabled').checked = saved;
      showToast(
        saved
          ? 'Doğrulama kodu klavye formatı açık'
          : 'Doğrulama kodu eski mesaj formatına döndü',
        'success',
      );
    } else {
      showToast(data?.message || 'Ayar kaydedilemedi', 'error');
      if ($('wapio-otp-keyboard-enabled')) $('wapio-otp-keyboard-enabled').checked = !enabled;
    }
  });
  $('wapio-compat-check-btn')?.addEventListener('click', runWapioCompatCheck);
  $('wapio-create-device-btn')?.addEventListener('click', wapioCreateDevice);
  $('wapio-get-qr-btn')?.addEventListener('click', wapioGetQr);
  $('wapio-session-status-btn')?.addEventListener('click', wapioCheckSessionStatus);
  $('wapio-save-webhook-btn')?.addEventListener('click', wapioSaveWebhook);

  $('refresh-my-tattoo-requests-btn')?.addEventListener('click', loadMyTattooRequests);
  $('tattoo-ref-search-btn')?.addEventListener('click', loadMyTattooRequests);
  $('tattoo-ref-search')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') loadMyTattooRequests();
  });
  $('refresh-undecided-requests-btn')?.addEventListener('click', loadUndecidedRequests);
  $('undecided-ref-search-btn')?.addEventListener('click', loadUndecidedRequests);
  $('undecided-ref-search')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') loadUndecidedRequests();
  });
  $('refresh-preconsult-requests-btn')?.addEventListener('click', loadPreconsultRequests);
  $('preconsult-ref-search-btn')?.addEventListener('click', loadPreconsultRequests);
  $('preconsult-ref-search')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') loadPreconsultRequests();
  });
  $('refresh-all-tattoo-requests-btn')?.addEventListener('click', loadAllTattooRequests);
  $('all-tattoo-ref-search-btn')?.addEventListener('click', loadAllTattooRequests);
  $('all-tattoo-ref-search')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') loadAllTattooRequests();
  });

  // View toggle — Randevular
  setupViewToggle('view-list-btn', 'view-table-btn',
    'appointments-list-view', 'appointments-table-view', 'all-appointments-table',
    'view-month-btn', 'appointments-month-view', 'all-appointments-month');

  // View toggle — Tüm Randevular (super admin)
  setupViewToggle('all-view-list-btn', 'all-view-table-btn',
    'all-appointments-list-view', 'all-appointments-table-view', 'all-appointments-table-container',
    'all-view-month-btn', 'all-appointments-month-view', 'all-appointments-month-container');
  $('apt-detail-close')?.addEventListener('click', closeAppointmentDetail);
  $('apt-detail-overlay')?.addEventListener('click', (e) => { if (e.target.id === 'apt-detail-overlay') closeAppointmentDetail(); });
  window.addEventListener('resize', () => refreshMonthViewsIfVisible());

  // Tüm Randevular filtre butonu
  $('load-all-appointments-btn')?.addEventListener('click', loadAllAppointments);
  $('reset-all-appointments-btn')?.addEventListener('click', () => {
    const s = $('all-appointments-start-date'); if (s) s.value = '';
    const e = $('all-appointments-end-date');   if (e) e.value = '';
    const sf = $('all-appointments-staff-filter'); if (sf) sf.value = '';
    loadAllAppointments();
  });
  $('all-appointments-staff-filter')?.addEventListener('change', () => {
    const tableView = $('all-appointments-table-view');
    if (tableView && tableView.style.display !== 'none') {
      void renderAppointmentsTable(_allAppointmentsData, 'all-appointments-table-container');
    }
    refreshMonthViewsIfVisible();
  });

  // Geçmiş Randevular filtre butonları
  $('load-past-appointments-btn')?.addEventListener('click', loadPastAppointments);
  $('reset-past-appointments-btn')?.addEventListener('click', () => {
    const s = $('past-appointments-start-date'); if (s) s.value = '';
    const e = $('past-appointments-end-date');   if (e) e.value = '';
    const sf = $('past-appointments-staff-filter'); if (sf) sf.value = '';
    loadPastAppointments();
  });

  initAdminPwa();
  ['login-phone', 'staff-phone'].forEach((id) => bindTrMobileInput($(id)));
  apptPhoneField('manual-appt-phone');
  // Yazılan tutar alandan çıkınca "50.000" biçiminde gösterilir (yanlış okunmasın).
  ['manual-appt-price', 'edit-appt-price'].forEach((id) => {
    $(id)?.addEventListener('blur', (e) => {
      const price = parsePriceInput(e.target.value);
      if (price > 0) e.target.value = formatPriceInput(price);
    });
  });

  // Tarayıcı: F5 ile devam. PWA: Beni hatırla varsa uygulamayı açınca panele gir.
  const token = getAdminToken();
  const staffRaw = getAdminStaffRaw();
  const sessionActive = sessionStorage.getItem(ADMIN_SESSION_ACTIVE_KEY) === '1';
  const restoreStandalone = isAdminStandalone() && hasRememberSession();

  if ((sessionActive || restoreStandalone) && token && staffRaw) {
    try {
      const staff = JSON.parse(staffRaw);
      const { ok, status } = await validateStoredAdminSession();
      if (status === 401) {
        clearAdminSession({ keepRememberPrefs: true });
      } else if (ok || (status === 0 && restoreStandalone)) {
        await enterAdminDashboard(staff);
        return;
      } else {
        clearAdminSession({ keepRememberPrefs: true });
      }
    } catch {
      clearAdminSession({ keepRememberPrefs: true });
    }
  }

  updateLoginModeUI();
  setPage(false);

  $('login-quick-btn')?.addEventListener('click', quickLogin);
  $('login-switch-account-btn')?.addEventListener('click', switchLoginAccount);
});

// =========================
// MOBILE SIDEBAR (hamburger)
// =========================

function closeSidebarIfOpen() {
  if (document.querySelector('.sidebar.active')) toggleSidebar();
}

function toggleSidebar() {
  const sidebar = document.querySelector('.sidebar');
  const overlay = $('sidebar-overlay');
  const hamburger = $('hamburger-btn');
  if (!sidebar || !overlay || !hamburger) return;
  sidebar.classList.toggle('active');
  overlay.classList.toggle('active');
  hamburger.classList.toggle('active');
}

function setGcalStatus(kind, label) {
  const wrap = $('gcal-connection-status');
  const labelEl = $('gcal-status-label');
  if (labelEl) labelEl.textContent = label;
  if (!wrap) return;
  wrap.classList.remove(
    'wapio-connection-status--unknown',
    'wapio-connection-status--connected',
    'wapio-connection-status--pending',
    'wapio-connection-status--error',
    'wapio-connection-status--unconfigured'
  );
  const map = { ok: 'connected', err: 'error', warn: 'pending', unknown: 'unknown' };
  wrap.classList.add(`wapio-connection-status--${map[kind] || 'unknown'}`);
}

function fillGcalCalendarSelect(calendars, selectedId) {
  const sel = $('gcal-calendar-select');
  const group = $('gcal-list-group');
  if (!sel || !group) return;
  const list = Array.isArray(calendars) ? calendars : [];
  if (list.length === 0) {
    group.style.display = 'none';
    return;
  }
  group.style.display = '';
  sel.innerHTML = '<option value="">— Seçin veya aşağıya yazın —</option>' +
    list.map((c) => {
      const id = escapeHtml(c.id || '');
      const name = escapeHtml(c.summary || c.id || '');
      const chosen = (c.id || '') === selectedId ? ' selected' : '';
      return `<option value="${id}"${chosen}>${name}</option>`;
    }).join('');
}

function formatGcalSyncAge(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '';
  const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (mins < 1) return 'az önce';
  if (mins < 60) return `${mins} dk önce`;
  const hours = Math.floor(mins / 60);
  const remaining = mins % 60;
  if (hours < 24) return remaining ? `${hours} sa ${remaining} dk önce` : `${hours} sa önce`;
  const days = Math.floor(hours / 24);
  return `${days} gün önce`;
}

function applyGcalSettings(s, calendars, queue) {
  if ($('gcal-enabled')) $('gcal-enabled').checked = !!s.enabled;
  if ($('gcal-sa-email')) $('gcal-sa-email').value = s.service_account_email || '';
  if ($('gcal-calendar-id')) $('gcal-calendar-id').value = s.calendar_id || '';
  fillGcalCalendarSelect(calendars, s.calendar_id || '');
  const sum = $('gcal-current-summary');
  const ageLabel = formatGcalSyncAge(s.last_sync_at);
  if (sum) {
    if (s.calendar_summary) {
      sum.hidden = false;
      sum.textContent = `Aktif takvim: ${s.calendar_summary}`;
    } else if (s.sync_active && ageLabel) {
      sum.hidden = false;
      sum.textContent = `Arka plan senkronu açık (admin girişi gerekmez). Son yoklama: ${ageLabel}`;
    } else {
      sum.hidden = true;
      sum.textContent = '';
    }
  }
  if (!s.credentials_ok) {
    setGcalStatus('err', 'Sunucuda Google kimlik dosyası yok');
  } else if (s.outbound_ok === false) {
    setGcalStatus('warn', s.probe_message || 'Kimlik dosyası duruyor; sunucu Google’a bağlanamıyor');
  } else if (s.sync_active && s.sync_stale) {
    setGcalStatus(
      'warn',
      s.probe_message || (ageLabel ? `Senkron gecikmiş · son yoklama ${ageLabel}` : 'Senkron gecikmiş')
    );
  } else if (s.sync_active && s.connected) {
    const live = ageLabel
      ? `Senkron çalışıyor · son yoklama ${ageLabel}`
      : 'Senkron çalışıyor (7/24, oturuma bağlı değil)';
    setGcalStatus('ok', s.calendar_summary ? `Bağlı: ${s.calendar_summary}` : live);
  } else if (s.enabled && s.calendar_id) {
    setGcalStatus('warn', 'Senkron açık görünüyor ama Google ağı doğrulanamadı');
  } else if (s.enabled) {
    setGcalStatus('warn', 'Takvim kimliği girilmedi');
  } else {
    setGcalStatus('unknown', 'Senkron kapalı');
  }
  applyGcalQueueStats(queue);
}

function applyGcalQueueStats(queue) {
  const wrap = $('gcal-queue-status');
  const summaryEl = $('gcal-queue-summary');
  if (!wrap || !summaryEl) return;
  const pending = queue && queue.pending;
  const dead = queue && queue.dead;
  if (pending == null && dead == null) {
    wrap.hidden = true;
    return;
  }
  wrap.hidden = false;
  wrap.classList.toggle('gcal-queue-status--dead', Number(dead || 0) > 0);
  const pendingN = Number(pending || 0);
  const deadN = Number(dead || 0);
  const oldest = queue.oldest_pending
    ? ` En eski bekleyen: ${String(queue.oldest_pending).replace('T', ' ').slice(0, 16)}`
    : '';
  summaryEl.textContent = `Bekleyen: ${pendingN} · Bırakılan: ${deadN}.${oldest}`;
}

const WELCOME_MESSAGE_FIELDS = [
  { key: '{business_name}', label: 'Stüdyo adı' },
  { key: '{randevu_url}', label: 'Randevu linki' },
  { key: '{phone}', label: 'Telefon' },
  { key: '{address}', label: 'Adres' },
  { key: '{hours}', label: 'Çalışma saatleri' },
];

let _welcomeMessageState = {
  defaultTemplate: '',
  placeholderValues: {},
  maxLength: 4000,
  savedText: '',
  isCustom: false,
};

function syncWelcomeEnabledToggles(enabled) {
  ['wapio-welcome-enabled', 'msg-welcome-enabled'].forEach((id) => {
    if ($(id)) $(id).checked = !!enabled;
  });
}

async function persistWelcomeMessageEnabled(checkbox) {
  const enabled = !!checkbox?.checked;
  const { ok, data } = await apiCall('/admin/evolution-settings', {
    method: 'PUT',
    body: JSON.stringify({ welcome_message_enabled: enabled }),
  });
  const saved =
    ok && data.success && data.settings?.welcome_message_enabled !== undefined
      ? !!data.settings.welcome_message_enabled
      : enabled;
  if (ok && data.success) {
    syncWelcomeEnabledToggles(saved);
    showToast(saved ? 'Karşılama mesajı açık' : 'Karşılama mesajı kapalı', 'success');
  } else {
    showToast(data?.message || 'Ayar kaydedilemedi', 'error');
    syncWelcomeEnabledToggles(!enabled);
  }
}

function applyWelcomePlaceholders(text, values) {
  let out = String(text || '');
  Object.entries(values || {}).forEach(([key, value]) => {
    out = out.split(key).join(value == null ? '' : String(value));
  });
  return out;
}

function formatWhatsappPreviewHtml(text) {
  let html = escapeHtml(text || '');
  html = html.replace(/\*(.+?)\*/g, '<strong>$1</strong>');
  html = html.replace(/_(.+?)_/g, '<em>$1</em>');
  return html;
}

function truncateChipValue(value) {
  const text = String(value || '').trim() || '—';
  return text.length > 42 ? `${text.slice(0, 40)}…` : text;
}

function renderWelcomeFieldChips() {
  const wrap = $('welcome-field-chips');
  if (!wrap) return;
  const values = _welcomeMessageState.placeholderValues || {};
  wrap.innerHTML = WELCOME_MESSAGE_FIELDS.map((field) => {
    const current = truncateChipValue(values[field.key]);
    return `<button type="button" class="msg-field-chip" data-token="${escapeHtml(field.key)}">
      <span class="msg-field-chip-label">${escapeHtml(field.label)}</span>
      <span class="msg-field-chip-value">${escapeHtml(current)}</span>
    </button>`;
  }).join('');
}

function insertAtEditor(text) {
  const editor = $('welcome-message-editor');
  if (!editor) return;
  const start = editor.selectionStart ?? editor.value.length;
  const end = editor.selectionEnd ?? start;
  editor.value = editor.value.slice(0, start) + text + editor.value.slice(end);
  const pos = start + text.length;
  editor.focus();
  editor.setSelectionRange(pos, pos);
  refreshWelcomeMessagePreview();
}

function insertWelcomeField(token) {
  if (!token) return;
  insertAtEditor(token);
}

function wrapWelcomeSelection(before, after) {
  const editor = $('welcome-message-editor');
  if (!editor) return;
  const start = editor.selectionStart ?? 0;
  const end = editor.selectionEnd ?? 0;
  const selected = editor.value.slice(start, end) || 'metin';
  const wrapped = `${before}${selected}${after}`;
  editor.value = editor.value.slice(0, start) + wrapped + editor.value.slice(end);
  const innerStart = start + before.length;
  editor.focus();
  editor.setSelectionRange(innerStart, innerStart + selected.length);
  refreshWelcomeMessagePreview();
}

function updateWelcomeDirtyState() {
  const editor = $('welcome-message-editor');
  const saveBtn = $('welcome-message-save-btn');
  const badge = $('welcome-message-badge');
  const current = editor?.value || '';
  const dirty = current !== (_welcomeMessageState.savedText || '');
  saveBtn?.classList.toggle('is-dirty', dirty);
  if (!badge) return;
  badge.classList.toggle('is-dirty', dirty);
  badge.classList.toggle('is-custom', !dirty && !!_welcomeMessageState.isCustom);
  if (dirty) badge.textContent = 'Kaydedilmedi';
  else badge.textContent = _welcomeMessageState.isCustom ? 'Özel metin' : 'Varsayılan';
}

function refreshWelcomeMessagePreview() {
  const editor = $('welcome-message-editor');
  const preview = $('welcome-message-preview');
  const count = $('welcome-message-count');
  const text = editor?.value || '';
  const maxLen = _welcomeMessageState.maxLength || 4000;
  if (count) count.textContent = `${text.length} / ${maxLen}`;
  if (preview) {
    const rendered = applyWelcomePlaceholders(text, _welcomeMessageState.placeholderValues);
    preview.classList.toggle('is-empty', !rendered.trim());
    preview.innerHTML = rendered.trim()
      ? formatWhatsappPreviewHtml(rendered)
      : 'Mesaj yazdıkça burada görünecek';
  }
  updateWelcomeDirtyState();
}

function applyWelcomeMessageSettings(data) {
  _welcomeMessageState.defaultTemplate = data.default_welcome_message || '';
  _welcomeMessageState.placeholderValues = data.placeholder_values || {};
  _welcomeMessageState.maxLength = Number(data.max_length) || 4000;
  _welcomeMessageState.isCustom = !!data.is_custom;
  const editor = $('welcome-message-editor');
  if (editor) {
    editor.maxLength = _welcomeMessageState.maxLength;
    editor.value = data.welcome_message || '';
  }
  _welcomeMessageState.savedText = editor?.value || '';
  const status = $('welcome-message-status');
  if (status) {
    status.textContent = data.is_custom
      ? 'Kayıtlı özel mesaj kullanılıyor.'
      : 'Şu an varsayılan karşılama mesajı kullanılıyor.';
  }
  renderWelcomeFieldChips();
  refreshWelcomeMessagePreview();
}

async function loadMessageSettings() {
  const [msgRes, evoRes] = await Promise.all([
    apiCall('/admin/message-settings'),
    apiCall('/admin/evolution-settings'),
  ]);
  if (!msgRes.ok || !msgRes.data?.success) {
    showToast(msgRes.data?.message || 'Mesaj ayarları yüklenemedi', 'error');
    return;
  }
  applyWelcomeMessageSettings(msgRes.data);
  if (evoRes.ok && evoRes.data?.settings) {
    syncWelcomeEnabledToggles(evoRes.data.settings.welcome_message_enabled !== false);
  }
}

async function saveWelcomeMessageSettings() {
  const text = $('welcome-message-editor')?.value || '';
  if (!text.trim()) {
    showToast('Karşılama mesajı boş olamaz', 'error');
    return;
  }
  const res = await apiCall('/admin/message-settings', {
    method: 'PUT',
    body: JSON.stringify({ welcome_message: text }),
  });
  if (!res.ok || !res.data?.success) {
    showToast(res.data?.message || 'Mesaj kaydedilemedi', 'error');
    return;
  }
  applyWelcomeMessageSettings(res.data);
  showToast('Karşılama mesajı kaydedildi', 'success');
}

async function resetWelcomeMessageEditor() {
  const confirmed = await customConfirm(
    'Varsayılana dön',
    'Yazdığınız metin varsayılan karşılama mesajıyla değişecek. Kaydetmeden kalıcı olmaz.',
  );
  if (!confirmed) return;
  const editor = $('welcome-message-editor');
  if (editor) editor.value = _welcomeMessageState.defaultTemplate || '';
  const status = $('welcome-message-status');
  if (status) status.textContent = 'Varsayılan yüklendi — kalıcı olması için kaydedin.';
  refreshWelcomeMessagePreview();
}

async function loadGoogleCalendarSettings() {
  setGcalStatus('unknown', 'Kontrol ediliyor…');
  const res = await apiCall('/admin/google-calendar-settings');
  if (!res.ok || !res.data?.success) {
    setGcalStatus('err', res.data?.message || 'Ayarlar yüklenemedi');
    return;
  }
  applyGcalSettings(res.data.settings || {}, res.data.calendars || [], res.data.queue || {});
}

async function saveGoogleCalendarSettings() {
  const payload = {
    enabled: !!$('gcal-enabled')?.checked,
    calendar_id: ($('gcal-calendar-id')?.value || '').trim(),
  };
  const res = await apiCall('/admin/google-calendar-settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
  if (!res.ok || !res.data?.success) {
    showToast(res.data?.message || 'Kaydedilemedi', 'error');
    return;
  }
  showToast(res.data.message || 'Kaydedildi', 'success');
  await loadGoogleCalendarSettings();
}

async function testGoogleCalendarSettings() {
  const calendarId = ($('gcal-calendar-id')?.value || '').trim();
  const btn = $('gcal-test-btn');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Deneniyor…';
  }
  const res = await apiCall('/admin/google-calendar-settings/test', {
    method: 'POST',
    body: JSON.stringify({ calendar_id: calendarId }),
  });
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = '<i class="fas fa-stethoscope"></i> Bağlantıyı dene';
  }
  if (res.ok && res.data?.success) {
    const name = res.data.calendar?.summary || calendarId;
    showToast(`Bağlantı başarılı: ${name}`, 'success');
    setGcalStatus('ok', `Bağlı: ${name}`);
    const sum = $('gcal-current-summary');
    if (sum) {
      sum.hidden = false;
      sum.textContent = `Aktif takvim: ${name}`;
    }
  } else {
    showToast(res.data?.message || 'Takvime erişilemedi', 'error');
    setGcalStatus('warn', res.data?.message || 'Takvime erişilemedi');
  }
}

async function copyGcalServiceEmail() {
  const email = ($('gcal-sa-email')?.value || '').trim();
  if (!email) {
    showToast('Kopyalanacak e-posta yok', 'error');
    return;
  }
  try {
    await navigator.clipboard.writeText(email);
    showToast('E-posta kopyalandı', 'success');
  } catch {
    showToast('Kopyalanamadı', 'error');
  }
}

$('hamburger-btn')?.addEventListener('click', (e) => {
  e.preventDefault();
  toggleSidebar();
});

$('sidebar-overlay')?.addEventListener('click', (e) => {
  e.preventDefault();
  toggleSidebar();
});

$('notif-bell-btn')?.addEventListener('click', (e) => {
  e.preventDefault();
  toggleNotifPanel();
});

$('notif-panel-overlay')?.addEventListener('click', () => {
  toggleNotifPanel(false);
});

$('notif-mark-all-read-btn')?.addEventListener('click', async () => {
  await apiCall('/admin/notifications/read-all', { method: 'POST', noBusy: true });
  await fetchNotifications();
});

$('notif-panel-list')?.addEventListener('click', async (e) => {
  const item = e.target.closest('.notif-item');
  if (!item) return;
  const id = item.dataset.id;
  if (!id || !item.classList.contains('unread')) return;
  item.classList.remove('unread');
  await markNotificationRead(id);
  const badge = $('notif-bell-badge');
  const current = parseInt(badge?.textContent || '0', 10) || 0;
  renderNotifBadge(Math.max(0, current - 1));
});

function syncPwaOfflineBanner() {
  const el = $('pwa-offline-banner');
  if (!el) return;
  el.hidden = navigator.onLine;
}

function visibleAdminOverlays() {
  return [...document.querySelectorAll('.modal-overlay')].filter((el) => {
    if (el.style.display === 'none') return false;
    if (el.hasAttribute('hidden')) return false;
    const display = el.style.display || getComputedStyle(el).display;
    return display !== 'none';
  });
}

function closeTopAdminOverlay() {
  const sidebar = document.querySelector('.sidebar');
  if (sidebar?.classList.contains('active')) {
    toggleSidebar();
    return true;
  }
  const open = visibleAdminOverlays();
  if (!open.length) return false;
  const top = open[open.length - 1];
  const closer = top.querySelector(
    '.close-btn, .modal-header .close-btn, [onclick*="close"], button[id$="-cancel"], button[id$="-dismiss"]'
  );
  if (closer) closer.click();
  else top.style.display = 'none';
  return true;
}

function initPwaBackButton() {
  window.addEventListener('popstate', () => {
    if (closeTopAdminOverlay()) {
      history.pushState({ roofAdminStay: 1 }, '');
    }
  });

  const maybePush = () => {
    if (visibleAdminOverlays().length || document.querySelector('.sidebar.active')) {
      if (history.state?.roofAdminStay !== 1) {
        history.pushState({ roofAdminStay: 1 }, '');
      }
    }
  };

  const observer = new MutationObserver(maybePush);
  document.querySelectorAll('.modal-overlay').forEach((el) => {
    observer.observe(el, { attributes: true, attributeFilter: ['style', 'hidden', 'class'] });
  });
  const sidebar = document.querySelector('.sidebar');
  if (sidebar) observer.observe(sidebar, { attributes: true, attributeFilter: ['class'] });
}

function initPwaInstallBanner() {
  const banner = $('pwa-install-banner');
  const btn = $('pwa-install-btn');
  const dismiss = $('pwa-install-dismiss');
  const text = $('pwa-install-text');
  if (!banner) return;
  if (isAdminStandalone() || localStorage.getItem(PWA_INSTALL_DISMISS_KEY) === '1') return;

  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const isSafari = /safari/i.test(navigator.userAgent) && !/crios|fxios|edgios/i.test(navigator.userAgent);
  let deferredPrompt = null;

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredPrompt = e;
    banner.hidden = false;
    if (text) text.textContent = 'Admin panelini ana ekrana ekleyin — tüm özellikler uygulama gibi açılır';
    if (btn) btn.hidden = false;
  });

  if (isIos && isSafari) {
    banner.hidden = false;
    if (text) text.textContent = 'Paylaş → Ana Ekrana Ekle ile uygulamayı yükleyin. Tüm panel özellikleri çalışır.';
    if (btn) btn.hidden = true;
  }

  btn?.addEventListener('click', async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    await deferredPrompt.userChoice.catch(() => null);
    deferredPrompt = null;
    banner.hidden = true;
  });

  dismiss?.addEventListener('click', () => {
    localStorage.setItem(PWA_INSTALL_DISMISS_KEY, '1');
    banner.hidden = true;
  });
}

function initPwaServiceWorker() {
  if (!('serviceWorker' in navigator)) return;
  // İlk kurulumda controllerchange tetiklenir; yalnızca zaten bir service worker varken
  // gelen değişiklik "yeni sürüm" demektir.
  const hadController = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (hadController) handlePanelUpdateAvailable(`sw-${Date.now() >> 16}`);
  });
  navigator.serviceWorker.register('/admin-sw.js', { scope: '/' }).then((reg) => {
    if (reg.waiting) showPanelUpdateBannerIfManual();
    reg.addEventListener('updatefound', () => {
      const incoming = reg.installing;
      if (!incoming) return;
      incoming.addEventListener('statechange', () => {
        if (incoming.state === 'installed' && navigator.serviceWorker.controller) {
          showPanelUpdateBannerIfManual();
        }
      });
    });
  }).catch(() => {});

  navigator.serviceWorker.addEventListener('message', (event) => {
    if (!event.data || event.data.type !== 'NAVIGATE') return;
    const page = pageFromUrl(event.data.url);
    if (!page) return;
    if (isAdminLoggedInView()) goToAdminPage(page);
    else _pendingDeepLinkPage = page; // giriş yapınca o sayfaya gidilir
  });

  $('pwa-update-btn')?.addEventListener('click', async () => {
    const reg = await navigator.serviceWorker.getRegistration();
    reg?.waiting?.postMessage({ type: 'SKIP_WAITING' });
    reloadForUpdate();
  });
}

// Bildirime dokununca açılacak sayfa: ?page=<nav data-page> (soğuk açılış) ya da
// service worker'dan gelen NAVIGATE mesajı (uygulama zaten açıksa).
// Otomatik yenilemeden önce bakılan sayfa saklanır; yenilenince aynı sekmeye dönülür.
const ADMIN_RESTORE_PAGE_KEY = 'adminRestorePage';

function takeRestorePage() {
  try {
    const page = sessionStorage.getItem(ADMIN_RESTORE_PAGE_KEY);
    sessionStorage.removeItem(ADMIN_RESTORE_PAGE_KEY);
    return page || null;
  } catch {
    return null;
  }
}

let _pendingDeepLinkPage = new URLSearchParams(window.location.search).get('page') || takeRestorePage();

function pageFromUrl(url) {
  try {
    return new URL(url, window.location.origin).searchParams.get('page') || null;
  } catch {
    return null;
  }
}

function goToAdminPage(page) {
  if (!page) return false;
  const nav = [...document.querySelectorAll('.nav-item')].find((el) => el.getAttribute('data-page') === page);
  if (!nav) return false;
  nav.click();
  return true;
}

function isAdminLoggedInView() {
  const dash = $('dashboard-page');
  return !!dash && getComputedStyle(dash).display !== 'none' && !!getAdminToken();
}

function consumePendingDeepLink() {
  const page = _pendingDeepLinkPage;
  if (!page) return;
  _pendingDeepLinkPage = null;
  try {
    const u = new URL(window.location.href);
    u.searchParams.delete('page');
    window.history.replaceState(window.history.state, '', u.pathname + u.search + u.hash);
  } catch {
    /* adres temizlenemezse sorun değil */
  }
  goToAdminPage(page);
}

// Uygulama bir süre arka planda kaldıktan sonra öne gelince bildirimleri ve açık olan
// liste sayfasını tazeler (mobilde arka plandaki zamanlayıcılar donar).
const RESUME_REFRESH_MIN_AWAY_MS = 15 * 1000;
const RESUME_REFRESH_PAGES = new Set([
  'dashboard', 'appointments', 'pending', 'my-tattoo-requests', 'undecided-requests',
  'preconsult-requests', 'all-tattoo-requests', 'all-appointments', 'past-appointments',
]);

async function refreshOnResume() {
  if (!isAdminLoggedInView()) return;
  fetchNotifications();
  void refreshMyAppointmentsBadge();
  // Açık bir pencere (form/modal) varken listeyi yenileme: yazılanlar kaybolmasın.
  if (visibleAdminOverlays().length) return;
  const page = document.querySelector('.nav-item.active')?.getAttribute('data-page');
  if (page && RESUME_REFRESH_PAGES.has(page)) await loadPageData(page);
}

// ---- Panelin yeni sürümünü kendiliğinden yakala ve yenile ----
// Arka planda açık kalan uygulama yeni sürümü kendi kendine göremez: service worker
// denetimi yalnızca açılışta/navigasyonda yapılır. Bu yüzden öne gelince ve düzenli
// aralıkla (1) service worker güncellemesini tetikler, (2) yayındaki sayfanın sürümünü
// yüklü sürümle karşılaştırır; farklıysa ve yazılan bir şey yoksa sayfayı yeniler.
const PANEL_UPDATE_CHECK_EVERY_MS = 10 * 60 * 1000;
const PANEL_AUTO_RELOAD_GUARD_KEY = 'adminAutoReloadGuard';
// Bu sayfalarda ayar formları var; kaydedilmemiş değişiklik kaybolmasın diye otomatik yenilenmez.
const PANEL_FORM_PAGES = new Set(['message-settings', 'google-calendar', 'api-settings']);

function currentPanelVersion() {
  const tag = [...document.querySelectorAll('script[src]')].find((el) => /admin\.js\?v=/.test(el.getAttribute('src')));
  const m = tag && tag.getAttribute('src').match(/admin\.js\?v=([0-9A-Za-z._-]+)/);
  return m ? m[1] : null;
}

async function fetchLivePanelVersion() {
  try {
    const res = await fetch(`${window.location.pathname}?_v=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) return null;
    const m = (await res.text()).match(/admin\.js\?v=([0-9A-Za-z._-]+)/);
    return m ? m[1] : null;
  } catch {
    return null;
  }
}

function isSafeToAutoReload() {
  if (visibleAdminOverlays().length) return false;
  const active = document.activeElement;
  if (active && ['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName) && active.value) return false;
  if (isAdminLoggedInView()) {
    const page = document.querySelector('.nav-item.active')?.getAttribute('data-page');
    if (page && PANEL_FORM_PAGES.has(page)) return false;
  }
  return true;
}

// Test edilebilsin diye ayrı fonksiyon.
function reloadPanel() {
  window.location.reload();
}

function reloadForUpdate() {
  try {
    const page = document.querySelector('.nav-item.active')?.getAttribute('data-page');
    if (page && isAdminLoggedInView()) sessionStorage.setItem(ADMIN_RESTORE_PAGE_KEY, page);
  } catch {
    /* sayfa saklanamazsa panele dönülür */
  }
  reloadPanel();
}

function showPanelUpdateBanner() {
  const bar = $('pwa-update-banner');
  if (bar) bar.hidden = false;
}

// Yeni service worker kurulunca sayfa kendiliğinden yenilenir (controllerchange); bant
// yalnızca otomatik yenileme güvenli değilse (kullanıcı bir şey yazıyorsa) gösterilir.
function showPanelUpdateBannerIfManual() {
  if (!isSafeToAutoReload()) showPanelUpdateBanner();
}

function handlePanelUpdateAvailable(liveVersion) {
  if (!isSafeToAutoReload()) {
    showPanelUpdateBanner(); // kullanıcı bir şey yazıyor: bandı göster, sonraki kontrolde tekrar denenir
    return false;
  }
  // Yenileme döngüsü koruması: aynı sürüm için 2 dakika içinde ikinci kez otomatik yenileme yok.
  try {
    const guard = JSON.parse(sessionStorage.getItem(PANEL_AUTO_RELOAD_GUARD_KEY) || 'null');
    if (guard && guard.version === liveVersion && Date.now() - guard.at < 2 * 60 * 1000) {
      showPanelUpdateBanner();
      return false;
    }
    sessionStorage.setItem(PANEL_AUTO_RELOAD_GUARD_KEY, JSON.stringify({ version: liveVersion, at: Date.now() }));
  } catch {
    /* koruma saklanamazsa yine de yenile */
  }
  reloadForUpdate();
  return true;
}

let _panelUpdateCheckRunning = false;

async function checkForPanelUpdate() {
  if (_panelUpdateCheckRunning || !navigator.onLine) return false;
  _panelUpdateCheckRunning = true;
  try {
    try {
      const reg = await navigator.serviceWorker?.getRegistration();
      await reg?.update();
    } catch {
      /* service worker güncellemesi başarısız olsa da sürüm karşılaştırması yapılır */
    }
    const installed = currentPanelVersion();
    const live = await fetchLivePanelVersion();
    if (installed && live && installed !== live) {
      return handlePanelUpdateAvailable(live);
    }
    return false;
  } finally {
    _panelUpdateCheckRunning = false;
  }
}

function initResumeRefresh() {
  let hiddenAt = 0;
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') {
      hiddenAt = Date.now();
      return;
    }
    const away = hiddenAt ? Date.now() - hiddenAt : 0;
    hiddenAt = 0;
    if (away >= RESUME_REFRESH_MIN_AWAY_MS) {
      // Önce yeni sürüm var mı bakılır (varsa ve güvenliyse sayfa yenilenir), yoksa veri tazelenir.
      checkForPanelUpdate().then((reloaded) => {
        if (!reloaded) refreshOnResume();
      });
    }
  });
  window.addEventListener('pageshow', (e) => {
    if (e.persisted) refreshOnResume();
  });
  window.addEventListener('online', () => { checkForPanelUpdate(); });
  // Ekran açık ve uygulama öndeyken de arada bir yeni sürüm kontrolü.
  setInterval(() => {
    if (document.visibilityState === 'visible') checkForPanelUpdate();
  }, PANEL_UPDATE_CHECK_EVERY_MS);
}

function initAdminPwa() {
  document.documentElement.classList.toggle('is-standalone', isAdminStandalone());
  syncPwaOfflineBanner();
  window.addEventListener('online', syncPwaOfflineBanner);
  window.addEventListener('offline', syncPwaOfflineBanner);
  initPwaBackButton();
  initPwaInstallBanner();
  initPwaServiceWorker();
  initResumeRefresh();
}

