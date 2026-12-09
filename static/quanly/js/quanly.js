/**
* Custom Admin JS for eApp.vn Admin Panel
*/
(function() {
  "use strict";

  const lang = (document.documentElement.lang || 'vi').toLowerCase();
  const I18N = {
    en: {
      search: 'Search...',
      no_results: 'No results found',
      upload_many: 'Upload multiple images',
      upload_one: 'Upload image',
      drop_hint: 'Drag and drop image here or click to select',
      format_many: 'PNG, JPG, WEBP. Multiple images allowed.',
      format_one: 'PNG, JPG, WEBP',
      change_img: 'Change image',
      remove_img: 'Remove image',
      files_selected: ' images selected',
      ready_upload: 'Ready to upload',
      current_img: 'Current image',
      click_replace: 'Click change image to replace',
    },
    'zh-hans': {
      search: '搜索...',
      no_results: '无结果',
      upload_many: '上传多张图片',
      upload_one: '上传图片',
      drop_hint: '拖拽图片至此处或点击选择',
      format_many: 'PNG, JPG, WEBP。可选择多张图片。',
      format_one: 'PNG, JPG, WEBP',
      change_img: '更换图片',
      remove_img: '移除图片',
      files_selected: ' 张图片已选择',
      ready_upload: '准备上传',
      current_img: '当前图片',
      click_replace: '点击更换图片以替换',
    },
    vi: {
      search: 'Tìm kiếm...',
      no_results: 'Không có kết quả',
      upload_many: 'Tải nhiều ảnh',
      upload_one: 'Tải ảnh lên',
      drop_hint: 'Kéo thả ảnh vào đây hoặc bấm để chọn',
      format_many: 'PNG, JPG, WEBP. Có thể chọn nhiều ảnh.',
      format_one: 'PNG, JPG, WEBP',
      change_img: 'Đổi ảnh',
      remove_img: 'Gỡ ảnh',
      files_selected: ' ảnh đã chọn',
      ready_upload: 'Sẵn sàng tải lên',
      current_img: 'Ảnh hiện tại',
      click_replace: 'Bấm đổi ảnh để thay thế',
    }
  };
  const t = I18N[lang] || (lang.startsWith('zh') ? I18N['zh-hans'] : (lang.startsWith('en') ? I18N.en : I18N.vi));

  // Helper functions
  const select = (el, all = false) => {
    el = el.trim();
    if (all) {
      return [...document.querySelectorAll(el)];
    } else {
      return document.querySelector(el);
    }
  };

  const on = (type, el, listener, all = false) => {
    const selectEl = select(el, all);
    if (selectEl) {
      if (all) {
        selectEl.forEach(e => e.addEventListener(type, listener));
      } else {
        selectEl.addEventListener(type, listener);
      }
    }
  };

  const onscroll = (el, listener) => {
    el.addEventListener('scroll', listener);
  };

  const backdrop = select('#sidebar-backdrop');

  function isMobile() {
    return window.innerWidth < 1200;
  }

  function closeSidebar() {
    const body = select('body');
    body.classList.remove('toggle-sidebar');
    const btn = select('.toggle-sidebar-btn');
    if (btn) {
      btn.classList.remove('bi-x');
      btn.classList.add('bi-list');
    }
    if (backdrop) {
      backdrop.classList.remove('show');
    }
  }

  if (select('.toggle-sidebar-btn')) {
    const initBtn = select('.toggle-sidebar-btn');
    if (select('body').classList.contains('toggle-sidebar')) {
      initBtn.classList.remove('bi-list');
      initBtn.classList.add('bi-x');
    }

    on('click', '.toggle-sidebar-btn', function() {
      const body = select('body');
      body.classList.toggle('toggle-sidebar');
      const isHidden = body.classList.contains('toggle-sidebar');
      this.classList.toggle('bi-list', !isHidden);
      this.classList.toggle('bi-x', isHidden);
      if (backdrop) {
        if (isHidden && isMobile()) {
          backdrop.classList.add('show');
        } else {
          backdrop.classList.remove('show');
        }
      }
    });
  }

  if (backdrop) {
    backdrop.addEventListener('click', closeSidebar);
  }

  // Header scroll helper: adds shadow/transparency modifications when scrolled
  const selectHeader = select('#header');
  if (selectHeader) {
    const headerScrolled = () => {
      if (window.scrollY > 50) {
        selectHeader.classList.add('header-scrolled');
      } else {
        selectHeader.classList.remove('header-scrolled');
      }
    };
    window.addEventListener('load', headerScrolled);
    onscroll(document, headerScrolled);
  }

  // Back to top button visibility behavior
  const backtotop = select('.back-to-top');
  if (backtotop) {
    const toggleBacktotop = () => {
      if (window.scrollY > 100) {
        backtotop.classList.add('active');
      } else {
        backtotop.classList.remove('active');
      }
    };
    window.addEventListener('load', toggleBacktotop);
    onscroll(document, toggleBacktotop);
  }

  // Initialize Bootstrap Tooltips
  document.addEventListener("DOMContentLoaded", () => {
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function(tooltipTriggerEl) {
      return new bootstrap.Tooltip(tooltipTriggerEl);
    });
  });

  // Handle Form Validation triggers
  const needsValidation = document.querySelectorAll('.needs-validation');
  Array.prototype.slice.call(needsValidation).forEach(function(form) {
    form.addEventListener('submit', function(event) {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add('was-validated');
    }, false);
  });

  function closeSearchSelects(except) {
    if (typeof window.closeCustomSelects === 'function') {
      window.closeCustomSelects(except);
      return;
    }
    document.querySelectorAll('.admin-search-select.is-open').forEach(function(wrapper) {
      if (wrapper !== except) {
        wrapper.classList.remove('is-open');
      }
    });
  }

  function initSearchSelects(scope) {
    if (typeof window.initCustomSelects === 'function') {
      window.initCustomSelects(scope);
      return;
    }
    const root = scope || document;
    const selector = 'select:not([multiple]):not([size]):not([data-native-select="true"]), select[size="1"]:not([multiple]):not([data-native-select="true"])';
    const selects = [];
    if (root.nodeType === 1 && root.matches && root.matches(selector)) {
      selects.push(root);
    }
    if (root.querySelectorAll) {
      root.querySelectorAll(selector).forEach(function(el) {
        selects.push(el);
      });
    }
    selects.forEach(function(selectEl) {
      if (selectEl.multiple) {
        return;
      }
      if (selectEl.closest('.admin-search-select')) {
        selectEl.classList.add('admin-native-select');
        selectEl.hidden = true;
        selectEl.dataset.searchSelectReady = 'true';
        return;
      }

      const options = Array.from(selectEl.options);
      const shouldSearch = selectEl.dataset.searchable === 'true' || options.length > 8;
      const wrapper = document.createElement('div');
      wrapper.className = 'admin-search-select custom-select-dropdown';
      if (selectEl.disabled) {
        wrapper.classList.add('is-disabled');
      }
      if (selectEl.classList.contains('form-select-sm') || selectEl.classList.contains('form-control-sm')) {
        wrapper.classList.add('admin-search-select--sm');
      }
      if (selectEl.classList.contains('ckeditor-line-height-control')) {
        wrapper.classList.add('admin-search-select--toolbar');
      }

      const trigger = document.createElement('button');
      trigger.type = 'button';
      trigger.className = 'admin-search-select__trigger';
      trigger.setAttribute('aria-haspopup', 'listbox');
      trigger.setAttribute('aria-expanded', 'false');

      const valueText = document.createElement('span');
      valueText.className = 'admin-search-select__value';
      if (selectEl.classList.contains('text-warning')) {
        valueText.classList.add('text-warning');
      }
      const chevron = document.createElement('i');
      chevron.className = 'bi bi-chevron-down';
      trigger.append(valueText, chevron);

      const menu = document.createElement('div');
      menu.className = 'admin-search-select__menu';

      let searchInput = null;
      if (shouldSearch) {
        const searchWrap = document.createElement('div');
        searchWrap.className = 'admin-search-select__search';
        searchInput = document.createElement('input');
        searchInput.type = 'search';
        searchInput.placeholder = t.search;
        searchInput.autocomplete = 'off';
        searchWrap.appendChild(searchInput);
        menu.appendChild(searchWrap);
      }

      const list = document.createElement('div');
      list.className = 'admin-search-select__list';
      list.setAttribute('role', 'listbox');
      menu.appendChild(list);

      selectEl.classList.add('admin-native-select');
      selectEl.hidden = true;
      selectEl.dataset.searchSelectReady = 'true';
      selectEl.parentNode.insertBefore(wrapper, selectEl);
      wrapper.append(selectEl, trigger, menu);

      function getSelectedOption() {
        return selectEl.options[selectEl.selectedIndex] || selectEl.options[0];
      }

      function updateValue() {
        const selected = getSelectedOption();
        valueText.textContent = selected ? selected.text : '';
        valueText.classList.toggle('is-placeholder', !selected || selected.value === '');
      }

      function renderOptions(query) {
        const normalizedQuery = (query || '').trim().toLowerCase();
        list.innerHTML = '';

        Array.from(selectEl.options).forEach(function(option) {
          const optionText = option.text || '';
          if (normalizedQuery && !optionText.toLowerCase().includes(normalizedQuery)) {
            return;
          }

          const item = document.createElement('button');
          item.type = 'button';
          item.className = 'admin-search-select__option';
          item.setAttribute('role', 'option');
          item.setAttribute('aria-selected', option.selected ? 'true' : 'false');
          item.dataset.value = option.value;

          const check = document.createElement('i');
          check.className = option.selected ? 'bi bi-check-lg' : 'bi';
          const label = document.createElement('span');
          label.textContent = optionText;
          item.append(check, label);

          item.addEventListener('click', function() {
            selectEl.value = option.value;
            selectEl.dispatchEvent(new Event('input', { bubbles: true }));
            selectEl.dispatchEvent(new Event('change', { bubbles: true }));
            updateValue();
            renderOptions(searchInput ? searchInput.value : '');
            wrapper.classList.remove('is-open');
            trigger.setAttribute('aria-expanded', 'false');
            trigger.focus();
          });

          list.appendChild(item);
        });

        if (!list.children.length) {
          const empty = document.createElement('div');
          empty.className = 'admin-search-select__empty';
          empty.textContent = t.no_results;
          list.appendChild(empty);
        }
      }

      trigger.addEventListener('click', function() {
        if (selectEl.disabled) {
          return;
        }
        const willOpen = !wrapper.classList.contains('is-open');
        closeSearchSelects(wrapper);
        wrapper.classList.toggle('is-open', willOpen);
        trigger.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
        if (willOpen) {
          renderOptions(searchInput ? searchInput.value : '');
          if (searchInput) {
            setTimeout(function() {
              searchInput.focus();
              searchInput.select();
            }, 0);
          }
        }
      });

      if (searchInput) {
        searchInput.addEventListener('input', function() {
          renderOptions(searchInput.value);
        });
        searchInput.addEventListener('keydown', function(event) {
          if (event.key === 'Escape') {
            wrapper.classList.remove('is-open');
            trigger.setAttribute('aria-expanded', 'false');
            trigger.focus();
          }
        });
      }

      selectEl.addEventListener('change', function() {
        updateValue();
        renderOptions(searchInput ? searchInput.value : '');
      });

      const observer = new MutationObserver(function() {
        if (!selectEl.classList.contains('admin-native-select')) {
          selectEl.classList.add('admin-native-select');
        }
        if (!selectEl.hidden) {
          selectEl.hidden = true;
        }
        updateValue();
        renderOptions(searchInput ? searchInput.value : '');
      });
      observer.observe(selectEl, { childList: true, subtree: true, attributes: true, attributeFilter: ['selected', 'disabled', 'class', 'hidden'] });

      updateValue();
      renderOptions('');
    });
  }

  document.addEventListener('click', function(event) {
    if (!event.target.closest('.admin-search-select')) {
      closeSearchSelects();
    }
  });

  document.addEventListener('keydown', function(event) {
    if (event.key === 'Escape') {
      closeSearchSelects();
    }
  });

  function isImageFileInput(input) {
    if (!input || input.type !== 'file' || input.dataset.kycReady === 'true' || input.closest('.kyc-upload')) {
      return false;
    }
    const accept = (input.getAttribute('accept') || '').toLowerCase();
    const name = (input.getAttribute('name') || '').toLowerCase();
    if (accept.includes('image') || input.classList.contains('kyc-file')) {
      return true;
    }
    return name === 'image' || name === 'logo' || name === 'photo';
  }

  function initKycUploads(scope) {
    const root = scope && scope.querySelectorAll ? scope : document;
    const inputs = [];
    if (root.matches && root.matches('input[type="file"]')) {
      inputs.push(root);
    }
    if (root.querySelectorAll) {
      root.querySelectorAll('input[type="file"]').forEach(function(input) {
        inputs.push(input);
      });
    }
    inputs.forEach(enhanceKycUpload);
  }

  function enhanceKycUpload(input) {
    if (!isImageFileInput(input)) {
      return;
    }
    if (!input.id) {
      input.id = 'kyc-file-' + Math.random().toString(36).slice(2, 9);
    }
    input.dataset.kycReady = 'true';
    input.classList.add('kyc-upload__input');

    const upload = document.createElement('div');
    upload.className = 'kyc-upload';
    const zone = document.createElement('div');
    zone.className = 'kyc-upload__zone';
    zone.tabIndex = 0;
    zone.setAttribute('role', 'button');
    zone.setAttribute('aria-controls', input.id);

    const empty = document.createElement('div');
    empty.className = 'kyc-upload__empty';
    const icon = document.createElement('span');
    icon.className = 'kyc-upload__icon';
    icon.innerHTML = '<i class="bi bi-cloud-arrow-up"></i>';
    const title = document.createElement('strong');
    title.className = 'kyc-upload__title';
    title.textContent = input.multiple ? t.upload_many : t.upload_one;
    const lead = document.createElement('span');
    lead.textContent = t.drop_hint;
    const hint = document.createElement('span');
    hint.className = 'kyc-upload__hint';
    hint.textContent = input.multiple ? t.format_many : t.format_one;
    empty.append(icon, title, lead, hint);

    const filled = document.createElement('div');
    filled.className = 'kyc-upload__filled';
    filled.hidden = true;
    const thumb = document.createElement('img');
    thumb.className = 'kyc-upload__thumb';
    thumb.alt = '';
    thumb.loading = 'lazy';
    const thumbs = document.createElement('div');
    thumbs.className = 'kyc-upload__thumbs';
    thumbs.hidden = true;
    const meta = document.createElement('div');
    meta.className = 'kyc-upload__meta';
    const name = document.createElement('span');
    name.className = 'kyc-upload__name';
    const status = document.createElement('span');
    status.className = 'kyc-upload__status';
    meta.append(name, status);
    filled.append(thumb, thumbs, meta);

    const actions = document.createElement('div');
    actions.className = 'kyc-upload__actions';
    actions.hidden = true;
    const changeBtn = document.createElement('button');
    changeBtn.type = 'button';
    changeBtn.className = 'btn btn-sm btn-outline-primary';
    changeBtn.textContent = t.change_img;
    const clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'btn btn-sm btn-outline-danger';
    clearBtn.textContent = t.remove_img;
    actions.append(changeBtn, clearBtn);

    zone.append(empty, filled);
    input.parentNode.insertBefore(upload, input);
    upload.append(zone, input, actions);

    const urls = [];
    function revoke() {
      urls.splice(0).forEach(function(url) {
        URL.revokeObjectURL(url);
      });
    }
    function clearBox() {
      return input.dataset.clear ? document.getElementById(input.dataset.clear) : null;
    }
    function render() {
      revoke();
      const files = Array.from(input.files || []);
      const cleared = clearBox() && clearBox().checked;
      thumbs.replaceChildren();
      if (files.length && !cleared) {
        zone.classList.add('is-filled');
        empty.hidden = true;
        filled.hidden = false;
        actions.hidden = false;
        clearBtn.hidden = false;
        name.textContent = files.length > 1 ? files.length + t.files_selected : files[0].name;
        status.textContent = t.ready_upload;
        if (files.length > 1) {
          thumb.hidden = true;
          thumbs.hidden = false;
          files.forEach(function(file) {
            if (!file.type || file.type.indexOf('image/') !== 0) {
              return;
            }
            const url = URL.createObjectURL(file);
            urls.push(url);
            const img = document.createElement('img');
            img.className = 'kyc-upload__mini';
            img.src = url;
            img.alt = file.name;
            img.loading = 'lazy';
            thumbs.appendChild(img);
          });
        } else {
          thumbs.hidden = true;
          thumb.hidden = false;
          const url = URL.createObjectURL(files[0]);
          urls.push(url);
          thumb.src = url;
          thumb.alt = files[0].name;
        }
        return;
      }
      const current = !cleared && input.dataset.current;
      if (current) {
        zone.classList.add('is-filled');
        empty.hidden = true;
        filled.hidden = false;
        actions.hidden = false;
        clearBtn.hidden = !clearBox();
        thumbs.hidden = true;
        thumb.hidden = false;
        thumb.src = current;
        thumb.alt = t.current_img;
        name.textContent = t.current_img;
        status.textContent = t.click_replace;
        return;
      }
      zone.classList.remove('is-filled');
      empty.hidden = false;
      filled.hidden = true;
      actions.hidden = true;
      thumb.removeAttribute('src');
    }

    function openPicker() {
      input.click();
    }
    zone.addEventListener('click', function(event) {
      if (event.target.closest('button')) {
        return;
      }
      openPicker();
    });
    zone.addEventListener('keydown', function(event) {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openPicker();
      }
    });
    ['dragenter', 'dragover'].forEach(function(type) {
      zone.addEventListener(type, function(event) {
        event.preventDefault();
        zone.classList.add('is-dragover');
      });
    });
    ['dragleave', 'drop'].forEach(function(type) {
      zone.addEventListener(type, function(event) {
        event.preventDefault();
        zone.classList.remove('is-dragover');
      });
    });
    zone.addEventListener('drop', function(event) {
      const transfer = new DataTransfer();
      Array.from(event.dataTransfer.files || []).forEach(function(file) {
        if (!file.type || file.type.indexOf('image/') === 0) {
          transfer.items.add(file);
        }
      });
      if (!input.multiple && transfer.files.length > 1) {
        const first = new DataTransfer();
        first.items.add(transfer.files[0]);
        input.files = first.files;
      } else {
        input.files = transfer.files;
      }
      const box = clearBox();
      if (box) {
        box.checked = false;
      }
      render();
    });
    input.addEventListener('change', function() {
      const box = clearBox();
      if (box && input.files && input.files.length) {
        box.checked = false;
      }
      render();
    });
    changeBtn.addEventListener('click', function(event) {
      event.preventDefault();
      event.stopPropagation();
      openPicker();
    });
    clearBtn.addEventListener('click', function(event) {
      event.preventDefault();
      event.stopPropagation();
      input.value = '';
      const box = clearBox();
      if (box) {
        box.checked = true;
      }
      render();
    });
    render();
  }

  document.addEventListener('DOMContentLoaded', function() {
    initSearchSelects(document);
    initKycUploads(document);
  });

  // Init via htmx:load (after the settle phase) instead of htmx:afterSwap:
  // during settling htmx resets class/style on id-matched elements to the
  // server-sent values, which would strip the .admin-native-select class
  // added here and reveal the native select next to the custom widget.
  if (window.htmx) {
    htmx.onLoad(function(content) {
      initSearchSelects(content);
      initKycUploads(content);
    });
  }

  // Giữ trạng thái bảng (bộ lọc, sắp xếp, trang) khi danh sách tự tải lại sau thêm/sửa/xoá và khi F5.
  // Khung danh sách (hx-trigger="... listChange from:body") nhớ URL GET cuối cùng đã tải vào nó
  // (phân trang, bấm tiêu đề cột, form lọc); listChange tải lại URL đó thay vì URL gốc.
  // Tham số của URL đó cũng được ghi lên thanh địa chỉ, lần nạp đầu (load) đọc lại từ đây.
  // Trang có nhiều bảng: bảng phụ khai báo data-list-key="x", tham số của nó trên URL trang là "x.sort", "x.page"...
  // data-list-url-ignore="a b": tham số chỉ dùng cho request htmx, không ghi lên URL trang.
  const LIST_RELOAD_EVENTS = ['listChange', 'warrantyList'];
  const LIST_RELOAD_SELECTOR = LIST_RELOAD_EVENTS.map(name => `[hx-trigger*="${name}"]`).join(', ');

  const listRoot = function(elt) {
    let root = null;
    let holder = elt.closest(LIST_RELOAD_SELECTOR);
    while (holder) {
      root = holder;
      holder = holder.parentElement && holder.parentElement.closest(LIST_RELOAD_SELECTOR);
    }
    return root;
  };

  const listPrefix = root => (root.dataset.listKey ? root.dataset.listKey + '.' : '');

  const ownsPageParam = function(root, name) {
    const prefix = listPrefix(root);
    if (prefix) {
      return name.startsWith(prefix);
    }
    return !select('[data-list-key]', true).some(other => name.startsWith(other.dataset.listKey + '.'));
  };

  const syncPageUrl = function(root, listUrl) {
    const ignore = (root.dataset.listUrlIgnore || '').split(/\s+/);
    const params = new URLSearchParams(location.search);
    Array.from(params.keys()).forEach(name => {
      if (ownsPageParam(root, name)) {
        params.delete(name);
      }
    });
    new URL(listUrl, location.origin).searchParams.forEach((value, name) => {
      if (value !== '' && !ignore.includes(name)) {
        params.append(listPrefix(root) + name, value);
      }
    });
    const query = params.toString();
    const next = location.pathname + (query ? '?' + query : '') + location.hash;
    if (next !== location.pathname + location.search + location.hash) {
      history.replaceState(history.state, '', next);
    }
  };

  document.body.addEventListener('htmx:beforeSwap', function(evt) {
    const detail = evt.detail;
    if (!detail.shouldSwap || !detail.requestConfig || detail.requestConfig.verb !== 'get') {
      return;
    }
    if (!detail.xhr || !detail.xhr.responseURL || !detail.target) {
      return;
    }
    const url = new URL(detail.xhr.responseURL);
    const root = listRoot(detail.target);
    const rootGet = root && root.getAttribute('hx-get');
    if (!root || (rootGet && new URL(rootGet, location.origin).pathname !== url.pathname)) {
      return;
    }
    let holder = detail.target.closest(LIST_RELOAD_SELECTOR);
    while (holder) {
      holder.dataset.listUrl = url.pathname + url.search;
      holder = holder.parentElement && holder.parentElement.closest(LIST_RELOAD_SELECTOR);
    }
    // Chạy sau khi htmx tự cập nhật history (hx-push-url) cho lần swap này.
    setTimeout(() => syncPageUrl(root, url.pathname + url.search));
  });

  document.body.addEventListener('htmx:configRequest', function(evt) {
    const elt = evt.detail.elt;
    const trigger = evt.detail.triggeringEvent;
    if (!elt || !elt.dataset) {
      return;
    }
    if (trigger && LIST_RELOAD_EVENTS.includes(trigger.type) && elt.dataset.listUrl) {
      evt.detail.path = elt.dataset.listUrl;
      return;
    }
    // Trigger "load" không có event: lần nạp đầu của khung danh sách → lấy trạng thái từ URL trang.
    if (trigger || !elt.matches(LIST_RELOAD_SELECTOR) || listRoot(elt) !== elt) {
      return;
    }
    const prefix = listPrefix(elt);
    const entries = Array.from(new URLSearchParams(location.search)).filter(([name]) => ownsPageParam(elt, name));
    if (!entries.length) {
      return;
    }
    const path = new URL(evt.detail.path, location.origin);
    entries.forEach(([name]) => path.searchParams.delete(name.slice(prefix.length)));
    entries.forEach(([name, value]) => path.searchParams.append(name.slice(prefix.length), value));
    evt.detail.path = path.pathname + path.search;
  });

  // Auto-resize active echarts dynamically on sidebar expand/collapse or window resize
  const mainContainer = select('#main');
  if (mainContainer && typeof echarts !== 'undefined') {
    setTimeout(() => {
      const resizeObserver = new ResizeObserver(function() {
        const echartsList = select('.echart', true);
        echartsList.forEach(getEchart => {
          const chart = echarts.getInstanceByDom(getEchart);
          if (chart) {
            chart.resize();
          }
        });
      });
      resizeObserver.observe(mainContainer);
    }, 200);
  }

})();
