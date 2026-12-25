/* Ülke kodu seçicili telefon alanı (randevu sayfası, müşteri girişi, admin paneli).
 *
 * value() -> { empty, valid, value, key, national, code }
 *   value: sunucuya giden değer. Türkiye: 5XXXXXXXXX, yurt dışı: +<kod><numara>.
 *          "+" bilerek korunur; "+" olmadan 10 haneli yabancı numara Türk hattı sanılıyordu.
 *   key:   veritabanındaki biçim (yalnızca rakam) — arama/karşılaştırma için.
 */
(function (root) {
  const COMMON = [
    ['90', 'Türkiye / KKTC'], ['49', 'Almanya'], ['31', 'Hollanda'], ['33', 'Fransa'],
    ['44', 'Birleşik Krallık'], ['32', 'Belçika'], ['43', 'Avusturya'], ['41', 'İsviçre'],
    ['39', 'İtalya'], ['34', 'İspanya'], ['30', 'Yunanistan'], ['359', 'Bulgaristan'],
    ['46', 'İsveç'], ['45', 'Danimarka'], ['47', 'Norveç'], ['48', 'Polonya'],
    ['40', 'Romanya'], ['381', 'Sırbistan'], ['387', 'Bosna-Hersek'], ['355', 'Arnavutluk'],
    ['389', 'Kuzey Makedonya'], ['357', 'Kıbrıs (GKRY)'], ['7', 'Rusya / Kazakistan'],
    ['380', 'Ukrayna'], ['994', 'Azerbaycan'], ['995', 'Gürcistan'], ['1', 'ABD / Kanada'],
  ];
  const REST = [
    ['93', 'Afganistan'], ['376', 'Andorra'], ['244', 'Angola'], ['54', 'Arjantin'],
    ['61', 'Avustralya'], ['973', 'Bahreyn'], ['880', 'Bangladeş'], ['375', 'Belarus'],
    ['971', 'Birleşik Arap Emirlikleri'], ['591', 'Bolivya'], ['55', 'Brezilya'],
    ['213', 'Cezayir'], ['420', 'Çekya'], ['86', 'Çin'], ['593', 'Ekvador'],
    ['62', 'Endonezya'], ['372', 'Estonya'], ['251', 'Etiyopya'], ['212', 'Fas'],
    ['63', 'Filipinler'], ['970', 'Filistin'], ['358', 'Finlandiya'], ['233', 'Gana'],
    ['27', 'Güney Afrika'], ['82', 'Güney Kore'], ['385', 'Hırvatistan'], ['91', 'Hindistan'],
    ['852', 'Hong Kong'], ['964', 'Irak'], ['98', 'İran'], ['353', 'İrlanda'],
    ['972', 'İsrail'], ['354', 'İzlanda'], ['81', 'Japonya'], ['237', 'Kamerun'],
    ['382', 'Karadağ'], ['974', 'Katar'], ['254', 'Kenya'], ['996', 'Kırgızistan'],
    ['57', 'Kolombiya'], ['383', 'Kosova'], ['965', 'Kuveyt'], ['371', 'Letonya'],
    ['218', 'Libya'], ['423', 'Liechtenstein'], ['370', 'Litvanya'], ['961', 'Lübnan'],
    ['352', 'Lüksemburg'], ['36', 'Macaristan'], ['60', 'Malezya'], ['356', 'Malta'],
    ['52', 'Meksika'], ['20', 'Mısır'], ['976', 'Moğolistan'], ['373', 'Moldova'],
    ['377', 'Monako'], ['234', 'Nijerya'], ['998', 'Özbekistan'], ['92', 'Pakistan'],
    ['595', 'Paraguay'], ['51', 'Peru'], ['351', 'Portekiz'], ['221', 'Senegal'],
    ['65', 'Singapur'], ['421', 'Slovakya'], ['386', 'Slovenya'], ['252', 'Somali'],
    ['94', 'Sri Lanka'], ['249', 'Sudan'], ['963', 'Suriye'], ['966', 'Suudi Arabistan'],
    ['56', 'Şili'], ['992', 'Tacikistan'], ['66', 'Tayland'], ['886', 'Tayvan'],
    ['216', 'Tunus'], ['993', 'Türkmenistan'], ['598', 'Uruguay'], ['968', 'Umman'],
    ['962', 'Ürdün'], ['58', 'Venezuela'], ['84', 'Vietnam'], ['967', 'Yemen'],
    ['64', 'Yeni Zelanda'],
  ];
  const TR = '90';
  const OTHER = 'other';
  const CODES = COMMON.concat(REST).map(([code]) => code);

  const digitsOf = (v) => String(v || '').replace(/\D/g, '');
  // Ülke kodları önek çakışması içermez (ITU); ilk eşleşen tek adaydır.
  const matchCode = (digits) => CODES.find((c) => digits.startsWith(c)) || null;

  function cleanTr(value) {
    let d = digitsOf(value);
    if (d.startsWith('90')) d = d.slice(2);
    return d.replace(/^0+/, '');
  }

  function cleanNational(code, value) {
    if (code === TR) return cleanTr(value).slice(0, 15);
    let d = digitsOf(value);
    if (code !== '39') d = d.replace(/^0+/, ''); // İtalya'da baştaki 0 numaraya dahildir
    return d.slice(0, 15 - code.length);
  }

  function evaluate(code, text) {
    const raw = String(text || '').trim();
    if (code === OTHER || /^(\+|00)/.test(raw)) {
      const d = digitsOf(raw).replace(/^00/, '');
      if (!d) return { empty: true, valid: false, value: '', key: '', national: '', code };
      const known = matchCode(d);
      if (known) return evaluate(known, d.slice(known.length));
      return { empty: false, valid: /^[1-9]\d{7,14}$/.test(d), value: `+${d}`, key: d, national: d, code };
    }
    const national = cleanNational(code, raw);
    if (!national) return { empty: true, valid: false, value: '', key: '', national: '', code };
    if (code === TR) {
      return { empty: false, valid: /^5\d{9}$/.test(national), value: national, key: national, national, code };
    }
    const key = code + national;
    return { empty: false, valid: national.length >= 5 && key.length >= 8, value: `+${key}`, key, national, code };
  }

  /** Kayıtlı/yapıştırılmış numarayı ülke kodu + numara olarak ayırır. */
  function split(stored) {
    const raw = String(stored || '').trim();
    const d = digitsOf(raw).replace(/^00/, '');
    if (!d) return { code: TR, text: '' };
    if (!raw.startsWith('+') && /^5\d{9}$/.test(cleanTr(d))) return { code: TR, text: cleanTr(d) };
    const code = matchCode(d);
    return code ? { code, text: cleanNational(code, d.slice(code.length)) } : { code: OTHER, text: `+${d}` };
  }

  function mount(input, { codeHost = null, onCountryChange = null } = {}) {
    if (!input) return null;
    if (input._countryPhone) return input._countryPhone;

    let host = codeHost;
    if (!host) {
      const field = document.createElement('div');
      field.className = 'cp-field';
      input.parentNode.insertBefore(field, input);
      host = document.createElement('span');
      field.append(host, input);
    }
    host.classList.add('cp-code');
    host.textContent = '';
    const label = document.createElement('span');
    label.className = 'cp-code-text';
    const select = document.createElement('select');
    select.className = 'cp-select';
    select.setAttribute('aria-label', 'Ülke kodu');
    const addGroup = (title, rows) => {
      const group = document.createElement('optgroup');
      group.label = title;
      rows.forEach(([code, name]) => {
        group.append(new Option(code === OTHER ? name : `+${code} ${name}`, code));
      });
      select.append(group);
    };
    addGroup('Sık kullanılanlar', COMMON);
    addGroup('Diğer ülkeler', REST.concat([[OTHER, 'Listede yok (+ ile yazın)']]));
    host.append(label, select);

    input.setAttribute('inputmode', 'tel');
    input.setAttribute('maxlength', '22');

    let code = TR;
    let autoOther = false;
    let prevLength = 0;

    function setCode(next) {
      const changed = next !== code;
      code = next;
      select.value = next;
      label.textContent = next === OTHER ? '+…' : `+${next}`;
      input.placeholder = next === TR ? '5XX XXX XX XX' : (next === OTHER ? '+ülke kodu ve numara' : 'Telefon numarası');
      if (changed && onCountryChange) onCountryChange(next === TR);
    }

    function setText(text) {
      if (input.value !== text) input.value = text;
      prevLength = input.value.length;
    }

    function onInput() {
      const raw = input.value.trim();
      const bulk = raw.length - prevLength > 3; // yapıştırma / otomatik doldurma
      if (/^(\+|00)/.test(raw)) {
        const d = digitsOf(raw).replace(/^00/, '');
        const known = matchCode(d);
        if (known) {
          autoOther = false;
          setCode(known);
          setText(cleanNational(known, d.slice(known.length)));
        } else {
          if (code !== OTHER) autoOther = true;
          setCode(OTHER);
          setText(raw.startsWith('+') ? `+${d}` : raw);
        }
        return;
      }
      if (code === OTHER) {
        if (!raw && autoOther) {
          autoOther = false;
          setCode(TR);
        }
        setText(raw ? `+${digitsOf(raw)}` : '');
        return;
      }
      let d = digitsOf(raw);
      // "+"sız ama ülke koduyla yapıştırılmış numara (seçili ülke Türkiye değilse).
      if (bulk && code !== TR && d.length >= 11 && d.startsWith(code) && d.length - code.length >= 9) {
        d = d.slice(code.length);
      }
      setText(cleanNational(code, d));
    }

    input.addEventListener('input', onInput);
    select.addEventListener('change', () => {
      autoOther = false;
      const national = digitsOf(input.value);
      setCode(select.value);
      setText(code === OTHER ? (national ? `+${national}` : '') : cleanNational(code, national));
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
    });

    const api = {
      value: () => evaluate(code, input.value),
      set(stored) {
        const parts = split(stored);
        autoOther = false;
        setCode(parts.code);
        setText(parts.text);
      },
      errorMessage: () => (code === TR
        ? 'Geçerli bir cep numarası girin (5XX XXX XX XX). Yurt dışı numarası için +90’a dokunup ülkeyi seçin.'
        : 'Geçerli bir telefon numarası girin ve ülke kodunu kontrol edin.'),
    };
    input._countryPhone = api;
    api.set(input.value);
    return api;
  }

  root.CountryPhone = { mount, split, evaluate };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.CountryPhone;
})(typeof window !== 'undefined' ? window : globalThis);
