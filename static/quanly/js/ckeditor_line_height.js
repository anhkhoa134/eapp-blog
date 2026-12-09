(function() {
  "use strict";

  const LINE_HEIGHT_OPTIONS = [
    { label: "Mặc định (1.7)", value: "" },
    { label: "Giãn dòng 1.0", value: "1" },
    { label: "Giãn dòng 1.2", value: "1.2" },
    { label: "Giãn dòng 1.5", value: "1.5" },
    { label: "Giãn dòng 1.8", value: "1.8" },
    { label: "Giãn dòng 2.0", value: "2" },
  ];
  const LINE_HEIGHT_CLASS_MAP = {
    "line-height-100": "1",
    "line-height-120": "1.2",
    "line-height-150": "1.5",
    "line-height-180": "1.8",
    "line-height-200": "2",
  };
  const LINE_HEIGHT_CLASSES = Object.keys(LINE_HEIGHT_CLASS_MAP);

  function normalizeFontSizeValue(value) {
    if (!value) {
      return "";
    }

    const numericValue = parseFloat(String(value));
    return Number.isFinite(numericValue) ? String(numericValue) : "";
  }

  function applyFontSize(editor, value) {
    const numericValue = parseFloat(value);
    const fontSize = Number.isFinite(numericValue) && numericValue > 0
      ? `${numericValue}px`
      : undefined;

    editor.execute("fontSize", { value: fontSize });
    editor.editing.view.focus();
  }

  function attachFontSizeControl(editor) {
    const toolbarRoot = editor.ui.view.toolbar && editor.ui.view.toolbar.element;
    const toolbarElement = toolbarRoot
      ? toolbarRoot.querySelector(".ck-toolbar__items") || toolbarRoot
      : null;
    const command = editor.commands.get("fontSize");

    if (!toolbarElement || !command || toolbarElement.querySelector(".ckeditor-font-size-control")) {
      return;
    }

    const wrapper = document.createElement("label");
    wrapper.className = "ckeditor-font-size-control";
    wrapper.title = "Cỡ chữ";
    wrapper.setAttribute("aria-label", "Cỡ chữ");

    const input = document.createElement("input");
    input.type = "number";
    input.min = "1";
    input.step = "1";
    input.placeholder = "Size";
    input.inputMode = "numeric";

    const unit = document.createElement("span");
    unit.textContent = "px";

    function syncInput() {
      input.value = normalizeFontSizeValue(command.value);
    }

    function commitValue() {
      applyFontSize(editor, input.value);
      syncInput();
    }

    input.addEventListener("keydown", function(event) {
      if (event.key === "Enter") {
        event.preventDefault();
        commitValue();
      }
      if (event.key === "Escape") {
        input.value = normalizeFontSizeValue(command.value);
        editor.editing.view.focus();
      }
    });

    input.addEventListener("change", commitValue);
    input.addEventListener("blur", commitValue);
    command.on("change:value", syncInput);

    wrapper.appendChild(input);
    wrapper.appendChild(unit);

    const fontSizeDropdown = toolbarElement.querySelector(".ck-font-size-dropdown");
    if (fontSizeDropdown) {
      toolbarElement.insertBefore(wrapper, fontSizeDropdown);
    } else {
      toolbarElement.appendChild(wrapper);
    }

    syncInput();
  }

  function classListFromAttribute(attributeValue) {
    if (!attributeValue || !attributeValue.classes) {
      return [];
    }
    if (Array.isArray(attributeValue.classes)) {
      return attributeValue.classes;
    }
    if (attributeValue.classes instanceof Set) {
      return Array.from(attributeValue.classes);
    }
    if (typeof attributeValue.classes === "string") {
      return attributeValue.classes.split(/\s+/);
    }
    return [];
  }

  function styleMapFromAttribute(attributeValue) {
    return attributeValue && attributeValue.styles && typeof attributeValue.styles === "object"
      ? attributeValue.styles
      : {};
  }

  function getClassAttributeName(editor, viewName) {
    const ghs = editor.plugins.has("GeneralHtmlSupport") ? editor.plugins.get("GeneralHtmlSupport") : null;
    return ghs && typeof ghs.getGhsAttributeNameForElement === "function"
      ? ghs.getGhsAttributeNameForElement(viewName)
      : `html${viewName.charAt(0).toUpperCase()}${viewName.slice(1)}Attributes`;
  }

  function isEditableBlock(block) {
    return block && (
      block.is("element", "paragraph") ||
      block.is("element", "heading1") ||
      block.is("element", "heading2") ||
      block.is("element", "heading3") ||
      block.is("element", "heading4") ||
      block.is("element", "heading5") ||
      block.is("element", "heading6")
    );
  }

  function getBlockViewName(block) {
    if (block.is("element", "paragraph")) {
      return "p";
    }
    if (block.is("element", "heading1")) {
      return "h1";
    }
    if (block.is("element", "heading2")) {
      return "h2";
    }
    if (block.is("element", "heading3")) {
      return "h3";
    }
    if (block.is("element", "heading4")) {
      return "h4";
    }
    if (block.is("element", "heading5")) {
      return "h5";
    }
    if (block.is("element", "heading6")) {
      return "h6";
    }
    return "p";
  }

  function getSelectedLineHeight(editor) {
    const selectedBlocks = Array.from(editor.model.document.selection.getSelectedBlocks());
    const activeValues = selectedBlocks
      .filter(isEditableBlock)
      .map((block) => {
        const attributeName = getClassAttributeName(editor, getBlockViewName(block));
        const htmlAttributes = block.getAttribute(attributeName);
        const styles = styleMapFromAttribute(htmlAttributes);
        if (styles["line-height"]) {
          return styles["line-height"];
        }

        const classNames = classListFromAttribute(htmlAttributes);
        const className = LINE_HEIGHT_CLASSES.find((name) => classNames.includes(name));
        return className ? LINE_HEIGHT_CLASS_MAP[className] : "";
      });

    return activeValues.length && activeValues.every((value) => value === activeValues[0])
      ? activeValues[0]
      : "";
  }

  function applyLineHeight(editor, className) {
    if (!editor.plugins.has("GeneralHtmlSupport")) {
      return;
    }

    const ghs = editor.plugins.get("GeneralHtmlSupport");
    const selectedBlocks = Array.from(editor.model.document.selection.getSelectedBlocks())
      .filter(isEditableBlock);

    selectedBlocks.forEach((block) => {
      const viewName = getBlockViewName(block);

      LINE_HEIGHT_CLASSES.forEach((existingClass) => {
        ghs.removeModelHtmlClass(viewName, existingClass, block);
      });

      if (className) {
        ghs.setModelHtmlStyles(viewName, { "line-height": className }, block);
      } else {
        ghs.removeModelHtmlStyles(viewName, "line-height", block);
      }
    });

    editor.editing.view.focus();
  }

  function normalizeLineHeightClasses(data) {
    return data.replace(/class="([^"]*)"/g, function(match, classValue) {
      const classes = classValue.split(/\s+/).filter(Boolean);
      const lineHeightClasses = classes.filter((name) => LINE_HEIGHT_CLASSES.includes(name));
      if (lineHeightClasses.length < 2) {
        return match;
      }

      const cleanedClasses = classes.filter((className) => !LINE_HEIGHT_CLASSES.includes(className));
      cleanedClasses.push(lineHeightClasses[lineHeightClasses.length - 1]);
      return `class="${cleanedClasses.join(" ")}"`;
    });
  }

  function attachSubmitCleanup(editor) {
    const sourceElement = editor.sourceElement;
    const form = sourceElement ? sourceElement.closest("form") : null;
    if (!form || form.dataset.lineHeightCleanupAttached === "1") {
      return;
    }

    form.addEventListener("submit", function() {
      Object.values(window.editors || {}).forEach((instance) => {
        const data = normalizeLineHeightClasses(instance.getData());
        instance.setData(data);
        if (instance.sourceElement) {
          instance.sourceElement.value = data;
        }
      });
    });
    form.dataset.lineHeightCleanupAttached = "1";
  }

  function attachLineHeightControl(editor) {
    const toolbarRoot = editor.ui.view.toolbar && editor.ui.view.toolbar.element;
    const toolbarElement = toolbarRoot
      ? toolbarRoot.querySelector(".ck-toolbar__items") || toolbarRoot
      : null;
    if (!toolbarElement || toolbarElement.querySelector(".ckeditor-line-height-control")) {
      return;
    }

    const select = document.createElement("select");
    select.className = "ckeditor-line-height-control";
    select.title = "Giãn dòng";
    select.setAttribute("aria-label", "Giãn dòng");

    LINE_HEIGHT_OPTIONS.forEach((option) => {
      const item = document.createElement("option");
      item.value = option.value;
      item.textContent = option.label;
      select.appendChild(item);
    });

    select.addEventListener("change", function() {
      applyLineHeight(editor, select.value);
    });

    editor.model.document.selection.on("change:range", function() {
      select.value = getSelectedLineHeight(editor);
    });
    editor.model.document.on("change:data", function() {
      select.value = getSelectedLineHeight(editor);
    });

    toolbarElement.appendChild(select);
    select.value = getSelectedLineHeight(editor);
    attachSubmitCleanup(editor);
  }

  function registerCallbacks() {
    if (typeof window.ckeditorRegisterCallback !== "function") {
      return;
    }

    document.querySelectorAll(".content-editor-page .django_ckeditor_5[id]").forEach((element) => {
      window.ckeditorRegisterCallback(element.id, function(editor) {
        attachFontSizeControl(editor);
        attachLineHeightControl(editor);
      });
    });
  }

  registerCallbacks();
  document.addEventListener("DOMContentLoaded", registerCallbacks);
})();

