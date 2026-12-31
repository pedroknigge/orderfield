(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* ---------- clipboard ---------- */

  const copyStatus = $('#copy-status');
  let lastStatusMessage = '';

  const announce = (text) => {
    if (!copyStatus) return;
    let message = text;
    if (message === lastStatusMessage) message += '\u00A0';
    lastStatusMessage = message;
    copyStatus.textContent = message;
  };

  const legacyCopy = (text) => {
    const previousFocus = document.activeElement;
    const field = document.createElement('textarea');
    field.value = text;
    field.setAttribute('readonly', '');
    field.style.cssText = 'position:fixed;inset-block-start:0;opacity:0';
    document.body.appendChild(field);
    field.select();
    try {
      return document.execCommand('copy');
    } finally {
      field.remove();
      previousFocus?.focus?.({ preventScroll: true });
    }
  };

  const copyText = async (text) => {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return;
      } catch {
        // Fall through to the selection-based copy for browsers that deny the API.
      }
    }
    if (!legacyCopy(text)) throw new Error('Copy failed');
  };

  const flashCopied = (button, label, original) => {
    button.classList.add('is-copied');
    if (label) label.textContent = 'Copied';
    clearTimeout(button._copyTimer);
    button._copyTimer = setTimeout(() => {
      button.classList.remove('is-copied');
      if (label) label.textContent = original;
    }, 1800);
  };

  $$('[data-copy]').forEach((button) => {
    const label = $('.copy-label', button);
    const original = label ? label.textContent : '';

    button.addEventListener('click', async () => {
      const value = button.getAttribute('data-copy') || '';
      const message = button.getAttribute('data-copy-message') || 'Install command copied to the clipboard.';
      try {
        await copyText(value);
      } catch {
        announce('Copy failed. Select the command and copy it.');
        return;
      }
      flashCopied(button, label, original);
      announce(message);
    });
  });

  $$('.code-card').forEach((card) => {
    const bar = $('.card-bar', card);
    const code = $('pre code', card);
    if (!bar || !code) return;

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'copy-btn';
    button.textContent = 'Copy';
    button.setAttribute('aria-label', 'Copy code');

    button.addEventListener('click', async () => {
      try {
        await copyText(code.textContent);
      } catch {
        announce('Copy failed. Select the code and copy it.');
        return;
      }
      flashCopied(button, button, 'Copy');
      button.textContent = 'Copied';
      announce('Code copied to the clipboard.');
    });

    bar.appendChild(button);
  });

  /* ---------- install platform & agent prompt picker ---------- */

  const pickers = $$('[data-install-picker]');

  if (pickers.length) {
    const fallbackUnix = 'curl -fsSL https://github.com/pedroknigge/orderfield/releases/latest/download/install.sh | bash -s -- --global --from-release';
    const fallbackWindows = 'powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://github.com/pedroknigge/orderfield/releases/latest/download/install.ps1 | iex"';
    const installTargets = {
      unix: {
        label: 'macOS / Linux',
        copyMessage: 'macOS and Linux install command copied.',
        text: ($('#unix-install-cmd')?.textContent || fallbackUnix).trim(),
      },
      windows: {
        label: 'Windows',
        copyMessage: 'Windows install command copied.',
        text: ($('#windows-install-cmd')?.textContent || fallbackWindows).trim(),
      },
      agent: {
        label: 'Agent prompt',
        copyMessage: 'Agent install prompt copied.',
        text: ($('#agent-install-prompt')?.textContent || '').trim(),
      },
    };

    const hasPopover = Object.hasOwn(HTMLElement.prototype, 'popover');
    const hasInvokers = 'CommandEvent' in window;
    const hasAnchorPos = typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('position-area: block-end');
    const hasFocusGroup = 'focusGroup' in HTMLElement.prototype;
    const enterOnOpen = new WeakSet();
    const stepCommand = $('[data-install-step-cmd]');
    const platformHint = navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || '';
    let activeTarget = /win/i.test(platformHint) ? 'windows' : 'unix';

    const applyTarget = (key) => {
      const spec = installTargets[key];
      if (!spec || !spec.text) return;
      activeTarget = key;
      pickers.forEach((picker) => {
        const copyButton = $('[data-install-copy]', picker);
        const targetLabel = $('[data-install-target]', picker);
        if (copyButton) {
          copyButton.setAttribute('data-copy', spec.text);
          copyButton.setAttribute('data-copy-message', spec.copyMessage);
        }
        if (targetLabel) targetLabel.textContent = spec.label;
        $$('[data-install-option]', picker).forEach((option) => {
          option.setAttribute('aria-checked', String(option.getAttribute('data-install-option') === key));
        });
      });
      if (stepCommand && (key === 'unix' || key === 'windows')) {
        stepCommand.textContent = spec.text;
      }
    };

    const isMenuOpen = (menu) => (hasPopover ? menu.matches(':popover-open') : menu.classList.contains('is-open'));

    const positionMenu = (trigger, menu) => {
      if (hasAnchorPos) return;
      const tRect = trigger.getBoundingClientRect();
      const mRect = menu.getBoundingClientRect();
      const gap = 8;
      const margin = 12;
      const left = Math.max(margin, Math.min(tRect.right - mRect.width, window.innerWidth - mRect.width - margin));
      let top = tRect.bottom + gap;
      if (top + mRect.height > window.innerHeight - margin && tRect.top - gap - mRect.height >= margin) {
        top = tRect.top - gap - mRect.height;
      }
      menu.style.left = `${left}px`;
      menu.style.top = `${Math.max(margin, top)}px`;
    };

    const closeMenu = (trigger, menu, restoreFocus = false) => {
      if (!isMenuOpen(menu)) return;
      if (restoreFocus) trigger.focus({ preventScroll: true });
      if (hasPopover) menu.hidePopover();
      else {
        menu.classList.remove('is-open');
        trigger.setAttribute('aria-expanded', 'false');
      }
    };

    const openMenuFallback = (trigger, menu) => {
      pickers.forEach((other) => {
        const ot = $('.install-split__toggle', other);
        const om = $('.install-menu', other);
        if (ot && om && om !== menu) closeMenu(ot, om, false);
      });
      if (hasPopover) menu.showPopover({ source: trigger });
      else {
        menu.classList.add('is-open');
        trigger.setAttribute('aria-expanded', 'true');
        positionMenu(trigger, menu);
        if (enterOnOpen.has(menu)) {
          enterOnOpen.delete(menu);
          const focusTarget = $('[data-install-option][aria-checked="true"]', menu) || $('[data-install-option]', menu);
          focusTarget?.focus({ preventScroll: true });
        }
      }
    };

    const focusMenuItem = (menu) => {
      const target = $('[data-install-option][aria-checked="true"]', menu) || $('[data-install-option]', menu);
      target?.focus({ preventScroll: true });
    };

    const entries = pickers.map((picker) => {
      const trigger = $('.install-split__toggle', picker);
      const menu = $('.install-menu', picker);
      const group = $('[focusgroup~="menu"]', picker);
      const copyButton = $('[data-install-copy]', picker);
      const copyLabel = copyButton ? $('.copy-label', copyButton) : null;
      const originalLabel = copyLabel ? copyLabel.textContent : 'Copy';
      return { picker, trigger, menu, group, copyButton, copyLabel, originalLabel };
    }).filter((entry) => entry.trigger && entry.menu && entry.group);

    entries.forEach(({ picker, trigger, menu, group, copyButton, copyLabel, originalLabel }) => {
      let pointerOpen = false;

      if (!hasFocusGroup) {
        group.setAttribute('role', 'menu');
        group.querySelectorAll('button:not([role])').forEach((item) => {
          item.setAttribute('role', 'menuitem');
        });
        group.addEventListener('keydown', (event) => {
          if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
          const items = $$('button', group).filter((item) => !item.disabled && item.getAttribute('aria-disabled') !== 'true');
          const current = items.indexOf(document.activeElement);
          if (current < 0 || !items.length) return;
          const next = event.key === 'Home' ? 0
            : event.key === 'End' ? items.length - 1
            : (current + (event.key === 'ArrowUp' ? -1 : 1) + items.length) % items.length;
          event.preventDefault();
          event.stopImmediatePropagation();
          items[next].focus({ preventScroll: true });
        }, true);
      }

      trigger.addEventListener('pointerdown', () => {
        pointerOpen = true;
        setTimeout(() => { pointerOpen = false; }, 0);
      });

      trigger.addEventListener('keydown', (event) => {
        if ((event.key === 'Enter' || event.key === ' ') && !isMenuOpen(menu)) {
          enterOnOpen.add(menu);
        } else if (event.key === 'ArrowDown') {
          event.preventDefault();
          if (isMenuOpen(menu)) focusMenuItem(menu);
          else {
            enterOnOpen.add(menu);
            if (hasInvokers && hasPopover) trigger.click();
            else openMenuFallback(trigger, menu);
          }
        }
      });

      if (!hasInvokers || !hasPopover) {
        trigger.addEventListener('click', (event) => {
          event.preventDefault();
          if (isMenuOpen(menu)) closeMenu(trigger, menu, false);
          else {
            if (!pointerOpen) enterOnOpen.add(menu);
            openMenuFallback(trigger, menu);
          }
        });
      }

      if (hasPopover) {
        menu.addEventListener('toggle', (event) => {
          const open = event.newState === 'open';
          trigger.setAttribute('aria-expanded', String(open));
          if (open) {
            positionMenu(trigger, menu);
            if (enterOnOpen.has(menu)) {
              enterOnOpen.delete(menu);
              focusMenuItem(menu);
            }
          }
        });
      }

      menu.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          event.stopPropagation();
          closeMenu(trigger, menu, true);
        } else if (event.key === 'Tab') {
          closeMenu(trigger, menu, false);
        }
      });

      $$('[data-install-option]', menu).forEach((option) => {
        option.addEventListener('pointermove', () => {
          if (document.activeElement !== option) option.focus({ preventScroll: true });
        });

        option.addEventListener('click', async () => {
          const key = option.getAttribute('data-install-option') || 'unix';
          applyTarget(key);
          const spec = installTargets[key];
          closeMenu(trigger, menu, true);
          if (!spec || !spec.text) return;
          try {
            await copyText(spec.text);
          } catch {
            announce('Copy failed. Select the command and copy it.');
            return;
          }
          if (copyButton) flashCopied(copyButton, copyLabel, originalLabel);
          announce(spec.copyMessage);
        });
      });

      if (!hasPopover) {
        document.addEventListener('click', (event) => {
          if (isMenuOpen(menu) && !picker.contains(event.target)) closeMenu(trigger, menu, false);
        });
      }
    });

    document.addEventListener('focusin', (event) => {
      entries.forEach(({ picker, trigger, menu }) => {
        if (isMenuOpen(menu) && !picker.contains(event.target)) closeMenu(trigger, menu, false);
      });
    });

    if (!hasAnchorPos) {
      const repositionOpen = () => {
        entries.forEach(({ trigger, menu }) => {
          if (isMenuOpen(menu)) positionMenu(trigger, menu);
        });
      };
      window.addEventListener('resize', repositionOpen, { passive: true });
      window.addEventListener('scroll', repositionOpen, { passive: true });
    }

    applyTarget(activeTarget);
  }

  /* ---------- reveal on scroll ---------- */

  const revealTargets = $$('[data-reveal]');

  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('is-in');
        observer.unobserve(entry.target);
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -4% 0px' });

    revealTargets.forEach((element) => observer.observe(element));
  } else {
    revealTargets.forEach((element) => element.classList.add('is-in'));
  }

  /* ---------- auto-cycle the reported / proven demo ---------- */

  const gatePanel = document.querySelector('.gate-panel');
  const gateReported = document.getElementById('gate-bad');
  const gateProven = document.getElementById('gate-good');

  if (gatePanel && gateReported && gateProven) {
    const AUTO_SWITCH_MS = 5000;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let autoTimer = null;
    let userTookOver = false;
    let panelVisible = false;

    const canAutoSwitch = () => panelVisible && !userTookOver && !document.hidden && !reducedMotion.matches;

    const stopAutoSwitch = () => {
      if (autoTimer === null) return;
      window.clearInterval(autoTimer);
      autoTimer = null;
    };

    const startAutoSwitch = () => {
      if (!canAutoSwitch() || autoTimer !== null) return;
      autoTimer = window.setInterval(() => {
        if (!canAutoSwitch()) {
          stopAutoSwitch();
          return;
        }
        if (gateProven.checked) gateReported.checked = true;
        else gateProven.checked = true;
      }, AUTO_SWITCH_MS);
    };

    const panelObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        panelVisible = entry.isIntersecting;
        if (panelVisible) startAutoSwitch();
        else stopAutoSwitch();
      });
    }, { threshold: 0.05 });

    panelObserver.observe(gatePanel);

    [gateReported, gateProven].forEach((input) => {
      input.addEventListener('change', () => {
        userTookOver = true;
        stopAutoSwitch();
      });
      input.addEventListener('focus', () => {
        userTookOver = true;
        stopAutoSwitch();
      });
    });

    document.addEventListener('visibilitychange', () => {
      if (document.hidden) stopAutoSwitch();
      else startAutoSwitch();
    });

    reducedMotion.addEventListener('change', () => {
      if (reducedMotion.matches) stopAutoSwitch();
      else startAutoSwitch();
    });
  }

  /* ---------- light the four-step flow one by one ---------- */

  const flowSteps = document.querySelector('.gate-flow--four');

  if (flowSteps) {
    const flowCards = [...flowSteps.querySelectorAll('.flow-card')];
    const flowArrows = [...flowSteps.querySelectorAll('.flow-arrow')];
    const flowReduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    const STEP_MS = 1500;
    const LOOP_PAUSE_MS = 900;
    let flowTimer = null;
    let flowVisible = false;
    let flowStep = 0;

    const clearFlowTimer = () => {
      if (flowTimer !== null) {
        window.clearTimeout(flowTimer);
        flowTimer = null;
      }
    };

    const paintFlow = (index) => {
      flowCards.forEach((card, i) => card.classList.toggle('is-active', i === index));
      flowArrows.forEach((arrow, i) => arrow.classList.toggle('is-active', i === index));
    };

    const stopFlow = () => {
      clearFlowTimer();
      paintFlow(-1);
    };

    const tickFlow = () => {
      if (!flowVisible || document.hidden || flowReduced.matches) {
        stopFlow();
        return;
      }

      if (flowStep < flowCards.length) {
        paintFlow(flowStep);
        flowStep += 1;
        flowTimer = window.setTimeout(tickFlow, STEP_MS);
      } else {
        paintFlow(-1);
        flowStep = 0;
        flowTimer = window.setTimeout(tickFlow, LOOP_PAUSE_MS);
      }
    };

    const startFlow = () => {
      if (flowTimer !== null || !flowVisible || flowReduced.matches) return;
      flowStep = 0;
      tickFlow();
    };

    const flowObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        flowVisible = entry.isIntersecting;
        if (flowVisible) startFlow();
        else stopFlow();
      });
    }, { threshold: 0.15 });

    flowObserver.observe(flowSteps);

    document.addEventListener('visibilitychange', () => {
      if (document.hidden) stopFlow();
      else startFlow();
    });

    flowReduced.addEventListener('change', () => {
      if (flowReduced.matches) stopFlow();
      else startFlow();
    });
  }

  /* ---------- mobile menu ---------- */

  const menuButton = $('#menu-button');
  const mobileMenu = $('#mobile-menu');

  if (menuButton && mobileMenu) {
    const closeMenu = () => {
      mobileMenu.hidden = true;
      menuButton.setAttribute('aria-expanded', 'false');
      menuButton.setAttribute('aria-label', 'Open menu');
    };

    menuButton.addEventListener('click', () => {
      const open = mobileMenu.hidden;
      mobileMenu.hidden = !open;
      menuButton.setAttribute('aria-expanded', String(open));
      menuButton.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    });

    $$('a', mobileMenu).forEach((link) => link.addEventListener('click', closeMenu));

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !mobileMenu.hidden) {
        closeMenu();
        menuButton.focus();
      }
    });
  }

  /* ---------- active nav section ---------- */

  const navLinks = $$('.nav__links a');
  const sections = navLinks
    .map((link) => $(link.getAttribute('href')))
    .filter(Boolean);

  if ('IntersectionObserver' in window && sections.length) {
    const navObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        navLinks.forEach((link) => {
          link.classList.toggle('is-active', link.getAttribute('href') === `#${entry.target.id}`);
        });
      });
    }, { rootMargin: '-30% 0px -60% 0px', threshold: 0 });

    sections.forEach((section) => navObserver.observe(section));
  }
})();
