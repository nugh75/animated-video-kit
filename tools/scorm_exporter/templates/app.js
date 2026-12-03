(function () {
  'use strict';

  var video = document.getElementById('video');
  var videoWrap = document.getElementById('video-wrap');
  var toastEl = document.getElementById('toast');
  var quizOverlay = document.getElementById('quiz-overlay');
  var peekBar = document.getElementById('peek-bar');
  var quizBadge = document.getElementById('quiz-badge');
  var quizQuestion = document.getElementById('quiz-question');
  var quizBody = document.getElementById('quiz-body');
  var quizFeedback = document.getElementById('quiz-feedback');
  var quizMeta = document.getElementById('quiz-meta');
  var btnSubmit = document.getElementById('btn-submit');
  var btnContinue = document.getElementById('btn-continue');
  var btnPeek = document.getElementById('btn-peek');
  var btnBackToQuiz = document.getElementById('btn-back-to-quiz');

  var timelineWrap = document.getElementById('timeline-wrap');
  var timelineTrack = document.getElementById('timeline-track');
  var timelineWatched = document.getElementById('timeline-watched');
  var timelineProgress = document.getElementById('timeline-progress');
  var timeDisplay = document.getElementById('time-display');
  var btnPlay = document.getElementById('btn-play');
  var btnBack10 = document.getElementById('btn-back10');
  var btnCC = document.getElementById('btn-cc');
  var btnSpeed = document.getElementById('btn-speed');
  var btnMute = document.getElementById('btn-mute');
  var btnFullscreen = document.getElementById('btn-fullscreen');

  var scormStatusEl = document.getElementById('scorm-status');
  var progressPill = document.getElementById('progress-pill');
  var scorePill = document.getElementById('score-pill');
  var chapterListEl = document.getElementById('chapter-list');

  var summaryModal = document.getElementById('summary-modal');
  var btnSummary = document.getElementById('btn-summary');
  var btnCloseSummary = document.getElementById('btn-close-summary');
  var btnCloseSummary2 = document.getElementById('btn-close-summary-2');
  var btnReset = document.getElementById('btn-reset');
  var summaryScoreBig = document.getElementById('summary-score-big');
  var summaryScoreSub = document.getElementById('summary-score-sub');
  var summaryBadge = document.getElementById('summary-badge');
  var summaryTbody = document.getElementById('summary-tbody');

  var DATA = null;
  var state = {
    risposte: {},
    riflessioni: {},
    maxTime: 0,
    lastTime: 0
  };

  var activeQuiz = null;
  var selectedOption = null;
  var toastTimer = null;
  var speeds = [1, 1.25, 1.5, 0.75];
  var speedIdx = 0;

  function fmtTime(sec) {
    if (!isFinite(sec) || sec < 0) return '00:00';
    var m = Math.floor(sec / 60);
    var s = Math.floor(sec % 60);
    return (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.remove('visible');
    }, 2600);
  }

  function gradedInteractions() {
    return DATA.interazioni.filter(function (q) {
      return (q.tipo || 'scelta_multipla') === 'scelta_multipla';
    });
  }

  function isAnswered(q) {
    if ((q.tipo || 'scelta_multipla') === 'riflessione') {
      return typeof state.riflessioni[q.id] === 'string' && state.riflessioni[q.id].trim().length > 0;
    }
    return !!state.risposte[q.id];
  }

  function computeMetrics() {
    var graded = gradedInteractions();
    var answeredGraded = 0;
    var correct = 0;
    graded.forEach(function (q) {
      var r = state.risposte[q.id];
      if (r) {
        answeredGraded++;
        if (r.corretta) correct++;
      }
    });
    var totalAll = DATA.interazioni.length;
    var answeredAll = DATA.interazioni.filter(isAnswered).length;
    var pct = graded.length > 0 ? Math.round((correct / graded.length) * 100) : 100;
    var allDone = answeredAll === totalAll;
    return {
      gradedTotal: graded.length,
      answeredGraded: answeredGraded,
      correct: correct,
      totalAll: totalAll,
      answeredAll: answeredAll,
      pct: pct,
      allDone: allDone
    };
  }

  function syncScorm(forceCommit) {
    var m = computeMetrics();
    var hasGraded = m.gradedTotal > 0;
    progressPill.textContent = (hasGraded ? 'Quiz: ' : 'Risposte: ') + m.answeredAll + ' / ' + m.totalAll;
    if (hasGraded) {
      scorePill.style.display = 'inline-flex';
      if (m.answeredGraded > 0) {
        scorePill.textContent = 'Punteggio: ' + m.correct + '/' + m.gradedTotal + ' (' + m.pct + '%)';
      } else {
        scorePill.textContent = 'Punteggio: —';
      }
    } else {
      scorePill.style.display = m.allDone ? 'inline-flex' : 'none';
      scorePill.textContent = 'Completato';
    }

    state.lastTime = Math.floor(video.currentTime || 0);
    if (forceCommit) {
      ScormBridge.saveState(state, state.lastTime);
      ScormBridge.updateScoreAndStatus(m.pct, m.allDone, DATA.soglia_superamento, hasGraded);
    }
    renderMarkers();
    renderChapters();
  }

  function firstBlockingQuiz(targetSec) {
    if (!DATA.blocca_avanzamento) return null;
    for (var i = 0; i < DATA.interazioni.length; i++) {
      var q = DATA.interazioni[i];
      if (!isAnswered(q) && targetSec > q.secondi + 0.35) {
        return q;
      }
    }
    return null;
  }

  function openQuiz(q) {
    activeQuiz = q;
    selectedOption = null;
    video.pause();
    peekBar.classList.remove('visible');
    quizOverlay.classList.add('open');

    quizBadge.textContent = q.caso || 'Pausa di verifica';
    quizQuestion.textContent = q.domanda;
    quizMeta.textContent = (q.tipo === 'riflessione' ? 'Domanda aperta' : 'Scelta multipla') + ' · ' + fmtTime(q.secondi);
    quizFeedback.className = 'feedback-box';
    quizFeedback.textContent = '';

    quizBody.innerHTML = '';
    var already = isAnswered(q);

    if ((q.tipo || 'scelta_multipla') === 'riflessione') {
      var ta = document.createElement('textarea');
      ta.className = 'reflection-input';
      ta.id = 'reflection-input';
      ta.placeholder = q.placeholder || 'Scrivi qui una breve motivazione...';
      ta.value = state.riflessioni[q.id] || '';
      quizBody.appendChild(ta);

      btnSubmit.textContent = already ? 'Aggiorna risposta' : 'Salva riflessione';
      btnSubmit.disabled = false;
      btnSubmit.style.display = 'inline-block';
      btnContinue.style.display = already ? 'inline-block' : 'none';
      if (already) {
        quizFeedback.textContent = q.feedback_corretto || 'Risposta registrata.';
        quizFeedback.className = 'feedback-box visible info';
      }
      setTimeout(function () { ta.focus(); }, 30);
    } else {
      var list = document.createElement('div');
      list.className = 'options-list';
      var saved = state.risposte[q.id];

      q.opzioni.forEach(function (opt, idx) {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'option-btn';
        btn.dataset.optId = opt.id;
        btn.innerHTML = '<span class="option-key">' + String.fromCharCode(65 + idx) + '</span><span></span>';
        btn.lastChild.textContent = opt.testo;

        if (saved) {
          btn.disabled = true;
          if (opt.id === q.corretta) btn.classList.add('correct');
          else if (opt.id === saved.scelta && !saved.corretta) btn.classList.add('wrong');
        } else {
          btn.addEventListener('click', function () {
            selectedOption = opt.id;
            list.querySelectorAll('.option-btn').forEach(function (b) {
              b.classList.toggle('selected', b.dataset.optId === opt.id);
            });
            btnSubmit.disabled = false;
          });
        }
        list.appendChild(btn);
      });
      quizBody.appendChild(list);

      if (saved) {
        btnSubmit.style.display = 'none';
        btnContinue.style.display = 'inline-block';
        quizFeedback.textContent = saved.corretta ? q.feedback_corretto : q.feedback_errato;
        quizFeedback.className = 'feedback-box visible ' + (saved.corretta ? 'ok' : 'err');
      } else {
        btnSubmit.textContent = 'Verifica risposta';
        btnSubmit.disabled = true;
        btnSubmit.style.display = 'inline-block';
        btnContinue.style.display = 'none';
      }
    }
  }

  function submitActiveQuiz() {
    if (!activeQuiz) return;
    var q = activeQuiz;

    if ((q.tipo || 'scelta_multipla') === 'riflessione') {
      var ta = document.getElementById('reflection-input');
      var txt = ta ? ta.value.trim() : '';
      if (txt.length < 5) {
        showToast('Scrivi almeno una breve frase prima di proseguire.');
        return;
      }
      state.riflessioni[q.id] = txt;
      ScormBridge.recordInteraction(q.id, 'fill-in', txt, 'neutral');
      quizFeedback.textContent = q.feedback_corretto || 'Risposta registrata.';
      quizFeedback.className = 'feedback-box visible info';
      btnContinue.style.display = 'inline-block';
      syncScorm(true);
      return;
    }

    if (!selectedOption) return;
    var ok = selectedOption === q.corretta;
    state.risposte[q.id] = { scelta: selectedOption, corretta: ok };
    ScormBridge.recordInteraction(q.id, 'choice', selectedOption, ok ? 'correct' : 'wrong');

    quizBody.querySelectorAll('.option-btn').forEach(function (b) {
      b.disabled = true;
      if (b.dataset.optId === q.corretta) b.classList.add('correct');
      else if (b.dataset.optId === selectedOption && !ok) b.classList.add('wrong');
    });

    quizFeedback.textContent = ok ? q.feedback_corretto : q.feedback_errato;
    quizFeedback.className = 'feedback-box visible ' + (ok ? 'ok' : 'err');
    btnSubmit.style.display = 'none';
    btnContinue.style.display = 'inline-block';
    syncScorm(true);
  }

  function closeQuizAndResume() {
    if (!activeQuiz) return;
    var resumeAt = typeof activeQuiz.ripresa === 'number' ? activeQuiz.ripresa : activeQuiz.secondi + 0.6;
    activeQuiz = null;
    quizOverlay.classList.remove('open');
    peekBar.classList.remove('visible');
    if (video.currentTime < resumeAt) {
      video.currentTime = resumeAt;
    }
    video.play().catch(function () {});
  }

  function renderMarkers() {
    timelineTrack.querySelectorAll('.marker').forEach(function (m) { m.remove(); });
    var dur = video.duration || 0;
    if (!dur) return;
    DATA.interazioni.forEach(function (q) {
      var dot = document.createElement('button');
      dot.type = 'button';
      dot.className = 'marker';
      dot.style.left = ((q.secondi / dur) * 100) + '%';
      dot.title = (q.caso || q.id) + ' (' + fmtTime(q.secondi) + ')';
      if ((q.tipo || 'scelta_multipla') === 'riflessione') {
        if (isAnswered(q)) dot.classList.add('reflected');
      } else if (state.risposte[q.id]) {
        dot.classList.add(state.risposte[q.id].corretta ? 'correct' : 'wrong');
      }
      dot.addEventListener('click', function (ev) {
        ev.stopPropagation();
        var blocker = firstBlockingQuiz(q.secondi);
        if (blocker && blocker.id !== q.id) {
          showToast('Completa prima: ' + (blocker.caso || blocker.id));
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
        video.currentTime = q.secondi;
        openQuiz(q);
      });
      timelineTrack.appendChild(dot);
    });
  }

  function chapterStatusClass(ch) {
    var end = ch.fine != null ? ch.fine : Infinity;
    var related = DATA.interazioni.filter(function (q) {
      return q.secondi >= ch.inizio && q.secondi < end;
    });
    if (!related.length) return '';
    var anyPending = related.some(function (q) { return !isAnswered(q); });
    if (anyPending) return 'pending';
    var anyWrong = related.some(function (q) {
      return state.risposte[q.id] && !state.risposte[q.id].corretta;
    });
    if (anyWrong) return 'wrong';
    var hasGraded = related.some(function (q) { return !!state.risposte[q.id]; });
    return hasGraded ? 'correct' : 'reflected';
  }

  function renderChapters() {
    chapterListEl.innerHTML = '';
    var cur = video.currentTime || 0;
    var list = DATA.capitoli && DATA.capitoli.length
      ? DATA.capitoli
      : DATA.interazioni.map(function (q) {
          return { titolo: q.caso || q.id, inizio: q.secondi, fine: q.secondi + 5 };
        });

    list.forEach(function (ch) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chapter-item';
      var end = ch.fine != null ? ch.fine : Infinity;
      if (cur >= ch.inizio && cur < end) btn.classList.add('active');

      var stClass = chapterStatusClass(ch);
      var left = document.createElement('span');
      left.style.display = 'inline-flex';
      left.style.alignItems = 'center';
      left.style.gap = '8px';
      if (stClass) {
        var dot = document.createElement('span');
        dot.className = 'dot ' + stClass;
        left.appendChild(dot);
      }
      var lbl = document.createElement('span');
      lbl.textContent = ch.titolo;
      left.appendChild(lbl);

      var tm = document.createElement('span');
      tm.className = 'chapter-time';
      tm.textContent = fmtTime(ch.inizio);

      btn.appendChild(left);
      btn.appendChild(tm);
      btn.addEventListener('click', function () {
        var blocker = firstBlockingQuiz(ch.inizio);
        if (blocker) {
          showToast('Rispondi prima a «' + (blocker.caso || blocker.id) + '» per proseguire.');
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
        video.currentTime = ch.inizio;
        if (activeQuiz) {
          activeQuiz = null;
          quizOverlay.classList.remove('open');
          peekBar.classList.remove('visible');
        }
        video.play().catch(function () {});
      });
      chapterListEl.appendChild(btn);
    });
  }

  function openSummary() {
    var m = computeMetrics();
    var hasGraded = m.gradedTotal > 0;
    if (hasGraded) {
      summaryScoreBig.textContent = m.pct + '%';
      summaryScoreSub.textContent = m.correct + ' risposte corrette su ' + m.gradedTotal +
        ' (soglia superamento: ' + DATA.soglia_superamento + '%) · ' +
        m.answeredAll + ' / ' + m.totalAll + ' verifiche completate';
    } else {
      summaryScoreBig.textContent = m.answeredAll + ' / ' + m.totalAll;
      summaryScoreSub.textContent = 'Domande aperte completate · Le tue risposte sono salvate su Moodle';
    }

    if (!m.allDone) {
      summaryBadge.textContent = 'In corso';
      summaryBadge.className = 'pill warn';
    } else if (!hasGraded) {
      summaryBadge.textContent = 'Completato';
      summaryBadge.className = 'pill ok';
    } else if (m.pct >= DATA.soglia_superamento) {
      summaryBadge.textContent = 'Superato';
      summaryBadge.className = 'pill ok';
    } else {
      summaryBadge.textContent = 'Da rivedere';
      summaryBadge.className = 'pill warn';
    }

    summaryTbody.innerHTML = '';
    DATA.interazioni.forEach(function (q) {
      var tr = document.createElement('tr');
      var esito = 'Non svolta';
      var isOpen = (q.tipo || 'scelta_multipla') === 'riflessione';
      if (isOpen) {
        esito = isAnswered(q) ? state.riflessioni[q.id] : 'Non svolta';
      } else if (state.risposte[q.id]) {
        esito = state.risposte[q.id].corretta ? 'Corretta' : 'Errata';
      }
      tr.innerHTML = '<td></td><td></td><td></td><td></td>';
      tr.children[0].textContent = q.caso || q.id;
      tr.children[1].textContent = q.principio || '—';
      tr.children[2].textContent = esito;
      if (isOpen && isAnswered(q)) {
        tr.children[2].style.whiteSpace = 'pre-wrap';
        tr.children[2].style.fontStyle = 'italic';
      }
      var revBtn = document.createElement('button');
      revBtn.type = 'button';
      revBtn.className = 'btn';
      revBtn.style.padding = '4px 9px';
      revBtn.style.fontSize = '0.78rem';
      revBtn.textContent = 'Vai';
      revBtn.addEventListener('click', function () {
        summaryModal.classList.remove('open');
        var blocker = firstBlockingQuiz(q.secondi);
        if (blocker && blocker.id !== q.id) {
          showToast('Completa prima: ' + (blocker.caso || blocker.id));
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
        video.currentTime = q.secondi;
        openQuiz(q);
      });
      tr.children[3].appendChild(revBtn);
      summaryTbody.appendChild(tr);
    });

    summaryModal.classList.add('open');
  }

  function wireEvents() {
    btnPlay.addEventListener('click', function () {
      if (activeQuiz) return;
      if (video.paused) video.play().catch(function () {});
      else video.pause();
    });

    btnBack10.addEventListener('click', function () {
      if (activeQuiz) return;
      video.currentTime = Math.max(0, video.currentTime - 10);
    });

    if (btnCC) {
      btnCC.addEventListener('click', function () {
        var track = video.textTracks && video.textTracks[0];
        if (!track) return;
        var next = track.mode === 'showing' ? 'hidden' : 'showing';
        track.mode = next;
        btnCC.textContent = next === 'showing' ? 'CC: ON' : 'CC: OFF';
      });
    }

    btnSpeed.addEventListener('click', function () {
      speedIdx = (speedIdx + 1) % speeds.length;
      video.playbackRate = speeds[speedIdx];
      btnSpeed.textContent = speeds[speedIdx] + '×';
    });

    btnMute.addEventListener('click', function () {
      video.muted = !video.muted;
      btnMute.textContent = video.muted ? 'Muto' : 'Audio';
    });

    btnFullscreen.addEventListener('click', function () {
      if (!document.fullscreenElement) {
        (videoWrap.requestFullscreen || videoWrap.webkitRequestFullscreen).call(videoWrap);
      } else {
        document.exitFullscreen();
      }
    });

    btnSubmit.addEventListener('click', submitActiveQuiz);
    btnContinue.addEventListener('click', closeQuizAndResume);

    btnPeek.addEventListener('click', function () {
      quizOverlay.classList.remove('open');
      peekBar.classList.add('visible');
    });

    btnBackToQuiz.addEventListener('click', function () {
      peekBar.classList.remove('visible');
      quizOverlay.classList.add('open');
    });

    btnSummary.addEventListener('click', openSummary);
    btnCloseSummary.addEventListener('click', function () { summaryModal.classList.remove('open'); });
    btnCloseSummary2.addEventListener('click', function () { summaryModal.classList.remove('open'); });

    btnReset.addEventListener('click', function () {
      state.risposte = {};
      state.riflessioni = {};
      state.maxTime = 0;
      summaryModal.classList.remove('open');
      video.currentTime = 0;
      syncScorm(true);
      showToast('Quiz azzerati. Puoi riprovare dall’inizio.');
    });

    timelineWrap.addEventListener('click', function (ev) {
      var dur = video.duration || 0;
      if (!dur) return;
      var rect = timelineTrack.getBoundingClientRect();
      var ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
      var target = ratio * dur;
      var blocker = firstBlockingQuiz(target);
      if (blocker) {
        showToast('Rispondi prima a «' + (blocker.caso || blocker.id) + '» per proseguire.');
        video.currentTime = blocker.secondi;
        openQuiz(blocker);
        return;
      }
      video.currentTime = target;
    });

    video.addEventListener('play', function () { btnPlay.textContent = 'Pausa'; });
    video.addEventListener('pause', function () { btnPlay.textContent = 'Avvia'; });

    video.addEventListener('loadedmetadata', function () {
      timeDisplay.textContent = fmtTime(video.currentTime) + ' / ' + fmtTime(video.duration);
      var savedLoc = ScormBridge.getSavedLocation();
      if (savedLoc > 2 && savedLoc < video.duration - 2) {
        var blocker = firstBlockingQuiz(savedLoc);
        video.currentTime = blocker ? blocker.secondi : savedLoc;
      }
      renderMarkers();
      renderChapters();
    });

    var lastChapterBucket = -1;
    video.addEventListener('timeupdate', function () {
      var cur = video.currentTime || 0;
      var dur = video.duration || 0;

      if (!activeQuiz) {
        var blocker = firstBlockingQuiz(cur);
        if (blocker) {
          video.currentTime = blocker.secondi;
          openQuiz(blocker);
          return;
        }
      }

      if (cur > state.maxTime) state.maxTime = cur;
      if (dur > 0) {
        timelineProgress.style.width = ((cur / dur) * 100) + '%';
        timelineWatched.style.width = ((state.maxTime / dur) * 100) + '%';
      }
      timeDisplay.textContent = fmtTime(cur) + ' / ' + fmtTime(dur);

      var bucket = Math.floor(cur / 2);
      if (bucket !== lastChapterBucket) {
        lastChapterBucket = bucket;
        renderChapters();
      }
    });

    video.addEventListener('ended', function () {
      syncScorm(true);
      openSummary();
    });

    document.addEventListener('keydown', function (ev) {
      if (ev.target && (ev.target.tagName === 'TEXTAREA' || ev.target.tagName === 'INPUT')) return;
      if (ev.code === 'Space' && !activeQuiz) {
        ev.preventDefault();
        if (video.paused) video.play().catch(function () {});
        else video.pause();
      }
    });
  }

  function bootstrap() {
    var connected = ScormBridge.init();
    if (connected) {
      scormStatusEl.textContent = 'SCORM 1.2 · Connesso a Moodle';
      scormStatusEl.className = 'pill ok';
    } else {
      scormStatusEl.textContent = 'Anteprima locale (fuori LMS)';
      scormStatusEl.className = 'pill warn';
    }

    fetch('data.json')
      .then(function (r) { return r.json(); })
      .then(function (json) {
        DATA = json;
        DATA.interazioni.sort(function (a, b) { return a.secondi - b.secondi; });
        var saved = ScormBridge.loadState();
        if (saved && typeof saved === 'object') {
          state.risposte = saved.risposte || {};
          state.riflessioni = saved.riflessioni || {};
          state.maxTime = saved.maxTime || 0;
          state.lastTime = saved.lastTime || 0;
        }
        wireEvents();
        syncScorm(false);
      })
      .catch(function (err) {
        scormStatusEl.textContent = 'Errore caricamento dati';
        scormStatusEl.className = 'pill warn';
        console.error(err);
      });
  }

  bootstrap();
})();
