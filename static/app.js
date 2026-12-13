

const API = '';
let sessionId = sessionStorage.getItem('tcc-session-id');
if (!sessionId) { sessionId = crypto.randomUUID(); sessionStorage.setItem('tcc-session-id', sessionId); }
async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.set('X-Session-ID', sessionId);
    return fetch(url, {...options, headers});
}
let isStreaming = false;
let currentProvider = null;

const chatArea = document.getElementById('chatArea');
const chatInput = document.getElementById('chatInput');
const sendBtn = document.getElementById('sendBtn');
const analyzeBtn = document.getElementById('analyzeBtn');
const providerSelect = document.getElementById('providerSelect');
const modelSelect = document.getElementById('modelSelect');
const clearBtn = document.getElementById('clearBtn');
const statusDot = document.getElementById('statusDot');

const sidebarOverlay = document.getElementById('sidebarOverlay');
const fichasBtn = document.getElementById('fichasBtn');
const fichasSidebar = document.getElementById('fichasSidebar');
const fichasSidebarClose = document.getElementById('fichasSidebarClose');
const orientacoesBtn = document.getElementById('orientacoesBtn');
const orientacoesSidebar = document.getElementById('orientacoesSidebar');
const orientacoesSidebarClose = document.getElementById('orientacoesSidebarClose');

const fichaSubject = document.getElementById('fichaSubject');
const fichaFile = document.getElementById('fichaFile');
const fichaUploadBtn = document.getElementById('fichaUploadBtn');
const fichaSelectedFile = document.getElementById('fichaSelectedFile');
const fichaSubmitBtn = document.getElementById('fichaSubmitBtn');
const fichaList = document.getElementById('fichaList');

const orientacaoTitle = document.getElementById('orientacaoTitle');
const orientacaoTipo = document.getElementById('orientacaoTipo');
const orientacaoCurso = document.getElementById('orientacaoCurso');
const orientacaoDescription = document.getElementById('orientacaoDescription');
const orientacaoFile = document.getElementById('orientacaoFile');
const orientacaoUploadBtn = document.getElementById('orientacaoUploadBtn');
const orientacaoSelectedFile = document.getElementById('orientacaoSelectedFile');
const orientacaoSubmitBtn = document.getElementById('orientacaoSubmitBtn');
const orientacaoList = document.getElementById('orientacaoList');

const analyzeModalOverlay = document.getElementById('analyzeModalOverlay');
const analyzeModalClose = document.getElementById('analyzeModalClose');
const analyzeModalCancel = document.getElementById('analyzeModalCancel');
const analyzeModalSubmit = document.getElementById('analyzeModalSubmit');
const analyzeFileInput = document.getElementById('analyzeFileInput');
const analyzeFileBtn = document.getElementById('analyzeFileBtn');
const analyzeSelectedFile = document.getElementById('analyzeSelectedFile');

const systemBtn = document.getElementById('systemBtn');
const systemModalOverlay = document.getElementById('systemModalOverlay');
const systemModalClose = document.getElementById('systemModalClose');
const systemModalCancel = document.getElementById('systemModalCancel');
const systemModalSubmit = document.getElementById('systemModalSubmit');
const systemPromptText = document.getElementById('systemPromptText');
const systemTemperature = document.getElementById('systemTemperature');

document.addEventListener('DOMContentLoaded', () => {
    loadProviders();
    loadFichas();
    loadOrientacoes();
    chatInput.focus();

    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
    chatInput.addEventListener('input', autoResize);
    sendBtn.addEventListener('click', sendMessage);

    analyzeBtn.addEventListener('click', openAnalyzeModal);

    clearBtn.addEventListener('click', clearChat);
    modelSelect.addEventListener('change', changeModel);
    providerSelect.addEventListener('change', () => switchProvider(providerSelect.value));

    fichasBtn.addEventListener('click', openFichasSidebar);
    fichasSidebarClose.addEventListener('click', closeAllSidebars);
    orientacoesBtn.addEventListener('click', openOrientacoesSidebar);
    orientacoesSidebarClose.addEventListener('click', closeAllSidebars);
    sidebarOverlay.addEventListener('click', closeAllSidebars);

    fichaUploadBtn.addEventListener('click', () => fichaFile.click());
    fichaFile.addEventListener('change', () => {
        if (fichaFile.files[0]) {
            fichaSelectedFile.textContent = `📄 ${fichaFile.files[0].name}`;
            updateFichaSubmitState();
        }
    });
    fichaSubject.addEventListener('input', updateFichaSubmitState);
    fichaSubmitBtn.addEventListener('click', submitFicha);

    orientacaoUploadBtn.addEventListener('click', () => orientacaoFile.click());
    orientacaoFile.addEventListener('change', () => {
        if (orientacaoFile.files[0]) {
            orientacaoSelectedFile.textContent = `📄 ${orientacaoFile.files[0].name}`;
            updateOrientacaoSubmitState();
        }
    });
    orientacaoTitle.addEventListener('input', updateOrientacaoSubmitState);
    orientacaoTipo.addEventListener('change', () => {
        orientacaoCurso.disabled = orientacaoTipo.value !== 'curso';
        if (orientacaoCurso.disabled) orientacaoCurso.value = '';
        updateOrientacaoSubmitState();
    });
    orientacaoCurso.addEventListener('input', updateOrientacaoSubmitState);
    orientacaoSubmitBtn.addEventListener('click', submitOrientacao);

    analyzeModalClose.addEventListener('click', closeAnalyzeModal);
    analyzeModalCancel.addEventListener('click', closeAnalyzeModal);
    analyzeModalOverlay.addEventListener('click', (e) => {
        if (e.target === analyzeModalOverlay) closeAnalyzeModal();
    });
    analyzeFileBtn.addEventListener('click', () => analyzeFileInput.click());
    analyzeFileInput.addEventListener('change', () => {
        if (analyzeFileInput.files[0]) {
            analyzeSelectedFile.textContent = `📄 ${analyzeFileInput.files[0].name}`;
            analyzeModalSubmit.disabled = false;
        }
    });
    analyzeModalSubmit.addEventListener('click', submitAnalysis);

    systemBtn.addEventListener('click', openSystemModal);
    systemModalClose.addEventListener('click', closeSystemModal);
    systemModalCancel.addEventListener('click', closeSystemModal);
    systemModalSubmit.addEventListener('click', saveSystemPrompt);
    systemModalOverlay.addEventListener('click', (e) => {
        if (e.target === systemModalOverlay) closeSystemModal();
    });

    document.querySelectorAll('.welcome-chip').forEach(chip => {
        chip.addEventListener('click', () => {
            if (chip.id === 'welcomeAnalyze') {
                openAnalyzeModal();
            } else {
                chatInput.value = chip.textContent.replace(/^\s*\p{Extended_Pictographic}\s*/u, '').trim();
                autoResize();
                sendMessage();
            }
        });
    });
});

function autoResize() {
    chatInput.style.height = 'auto';
    chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + 'px';
}

function openFichasSidebar() {
    closeAllSidebars();
    fichasSidebar.classList.add('active');
    sidebarOverlay.classList.add('active');
    loadFichas();
}

function openOrientacoesSidebar() {
    closeAllSidebars();
    orientacoesSidebar.classList.add('active');
    sidebarOverlay.classList.add('active');
    loadOrientacoes();
}

function closeAllSidebars() {
    fichasSidebar.classList.remove('active');
    orientacoesSidebar.classList.remove('active');
    sidebarOverlay.classList.remove('active');
}

function updateFichaSubmitState() {
    fichaSubmitBtn.disabled = !(fichaSubject.value.trim() && fichaFile.files[0]);
}

function updateOrientacaoSubmitState() {
    const titleOk = orientacaoTitle.value.trim().length > 0;
    const fileOk = !!orientacaoFile.files[0];
    const cursoOk = orientacaoTipo.value !== 'curso' || orientacaoCurso.value.trim().length > 0;
    orientacaoSubmitBtn.disabled = !(titleOk && fileOk && cursoOk);
}

function openAnalyzeModal() {
    analyzeSelectedFile.textContent = '';
    analyzeFileInput.value = '';
    analyzeModalSubmit.disabled = true;
    analyzeModalOverlay.classList.add('active');
    showScopeHint();
}

async function showScopeHint() {
    const hint = document.getElementById('analysisScopeHint');
    if (!hint) return;
    hint.hidden = true;
    try {
        const requisitos = await (await fetch('/api/requirements')).json();
        if (!Array.isArray(requisitos) || !requisitos.length) return;
        const campos = new Map([['course', 'curso'], ['campus', 'campus'],
                                ['curriculum', 'currículo']]);
        const exigidos = new Set();
        let comVigencia = 0;
        for (const item of requisitos) {
            const spec = item.spec || item;
            for (const [chave, rotulo] of campos) if (spec[chave]) exigidos.add(rotulo);
            if (spec.valid_from || spec.valid_to) comVigencia++;
        }
        if (comVigencia) exigidos.add('semestre');
        if (!exigidos.size) return;
        hint.textContent = `${requisitos.length} requisito(s) cadastrado(s) dependem de ` +
            `${[...exigidos].join(', ')}. Deixar em branco faz as seções cobertas por eles ` +
            `voltarem como "não foi possível verificar".`;
        hint.hidden = false;
    } catch (_) {  }
}

function closeAnalyzeModal() {
    analyzeModalOverlay.classList.remove('active');
}

async function openSystemModal() {
    try {
        const res = await apiFetch(`${API}/api/system_prompt`);
        const data = await res.json();
        systemPromptText.value = data.system_prompt || '';
        systemTemperature.value = data.temperature ?? 0.3;
    } catch (e) {
        console.error(e);
    }
    systemModalOverlay.classList.add('active');
}

function closeSystemModal() {
    systemModalOverlay.classList.remove('active');
}

async function saveSystemPrompt() {
    try {
        await apiFetch(`${API}/api/system_prompt`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                system_prompt: systemPromptText.value,
                temperature: parseFloat(systemTemperature.value),
            }),
        });
        addSystemMessage('✓ Configuração do agente salva', 'success');
    } catch (e) {
        addSystemMessage('Erro ao salvar configuração', 'error');
    }
    closeSystemModal();
}

async function loadProviders() {
    try {
        const res = await apiFetch(`${API}/api/providers`);
        const data = await res.json();
        currentProvider = data.current;

        providerSelect.innerHTML = '';
        (data.providers || []).forEach(p => {
            const opt = document.createElement('option');
            opt.value = p.id;
            const localTag = p.is_local ? ' (local)' : '';
            const cfgTag = p.configured ? '' : ' [sem chave]';
            opt.textContent = `${p.icon || ''} ${p.name}${localTag}${cfgTag}`;
            if (!p.configured) opt.disabled = true;
            if (p.id === currentProvider) opt.selected = true;
            providerSelect.appendChild(opt);
        });

        loadModels();
    } catch (e) {
        console.error('Falhou ao carregar providers:', e);
    }
}

async function switchProvider(provider) {
    if (!provider || provider === currentProvider || isStreaming) return;
    try {
        const res = await apiFetch(`${API}/api/provider`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ provider }),
        });
        const data = await res.json();
        if (data.error) {
            addSystemMessage(`⚠️ ${data.error}`, 'error');
            providerSelect.value = currentProvider;
            return;
        }
        currentProvider = provider;
        addSystemMessage(`Provedor alterado para: ${provider}`, 'success');
        loadModels();
    } catch (e) {
        addSystemMessage('Erro ao alterar provider', 'error');
    }
}

async function loadModels() {
    try {
        const res = await apiFetch(`${API}/api/models`);
        const data = await res.json();

        modelSelect.innerHTML = '';
        if (data.models && data.models.length > 0) {
            data.models.forEach(m => {
                const opt = document.createElement('option');
                opt.value = m;
                opt.textContent = m;
                if (m === data.current) opt.selected = true;
                modelSelect.appendChild(opt);
            });
            statusDot.classList.add('connected');
        } else {
            const opt = document.createElement('option');
            opt.value = '';
            opt.textContent = '— sem modelos —';
            modelSelect.appendChild(opt);
            statusDot.classList.remove('connected');
        }
    } catch (e) {
        console.error('Falhou ao carregar modelos:', e);
        statusDot.classList.remove('connected');
    }
}

async function changeModel() {
    const model = modelSelect.value;
    if (!model) return;
    try {
        await apiFetch(`${API}/api/model`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ model }),
        });
        addSystemMessage(`Modelo: ${model}`, 'success');
    } catch (e) {
        addSystemMessage('Erro ao alterar modelo', 'error');
    }
}

async function sendMessage() {
    const message = chatInput.value.trim();
    if (!message || isStreaming) return;

    const welcome = document.getElementById('welcome');
    if (welcome) welcome.remove();

    addMessage('user', message);

    chatInput.value = '';
    chatInput.style.height = 'auto';

    isStreaming = true;
    sendBtn.disabled = true;

    const { messageContent, messageEl } = addMessage('assistant', '', true);

    try {
        const res = await apiFetch(`${API}/api/chat`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message }),
        });

        const fullText = await streamSSE(res, messageContent, (data) => {
            if (data.type === 'orientacoes') {
                appendBadge(messageContent, '📜 Orientações: ' + data.sources.join(', '), 'orient');
            }
        });

        messageContent.innerHTML = renderMarkdown(fullText);
    } catch (e) {
        messageContent.innerHTML = `<span class="text-red-600">Erro: ${escapeHtml(e.message)}</span>`;
    } finally {
        const typing = messageEl.querySelector('.typing-indicator');
        if (typing) typing.remove();
        isStreaming = false;
        sendBtn.disabled = false;
        chatInput.focus();
        scrollToBottom();
    }
}

async function submitAnalysis() {
    const file = analyzeFileInput.files[0];
    if (!file || isStreaming) return;

    closeAnalyzeModal();

    const welcome = document.getElementById('welcome');
    if (welcome) welcome.remove();

    addMessage('user', `🔍 Analisar plano: ${file.name}`);

    isStreaming = true;
    sendBtn.disabled = true;

    const { messageContent, messageEl } = addMessage('assistant', '', true);

    const formData = new FormData();
    formData.append('file', file);
    for (const [field, id] of [['semester', 'analysisSemester'], ['course', 'analysisCourse'],
            ['campus', 'analysisCampus'], ['curriculum', 'analysisCurriculum'], ['mode', 'analysisMode']]) {
        const value = document.getElementById(id).value.trim();
        if (value) formData.append(field, value);
    }
    let resultEvent = null;

    try {
        const res = await apiFetch(`${API}/api/analyze`, { method: 'POST', body: formData });

        if (!res.ok) {
            let errMsg = `Erro ${res.status}`;
            let available = null;
            try {
                const j = await res.json();
                if (j && j.error) errMsg = j.error;
                if (j && j.available_fichas) available = j.available_fichas;
            } catch (_) {  }

            let html = `<div class="error-box">
                <span class="error-icon">⚠️</span>
                <div class="error-body">
                    <div class="error-title">Não foi possível analisar</div>
                    <div class="error-msg">${escapeHtml(errMsg)}</div>`;
            if (available && available.length) {
                html += `<div class="error-extra">
                    <strong>Fichas cadastradas atualmente:</strong>
                    <ul>${available.map(f => `<li>${escapeHtml(f)}</li>`).join('')}</ul>
                </div>`;
            }
            html += `</div></div>`;
            messageContent.innerHTML = html;
            return;
        }

        const fullText = await streamSSE(res, messageContent, (data) => {
            if (data.type === 'result') resultEvent = data;
            if (data.type === 'info') {
                const parts = [];
                if (data.ficha_used) {
                    const auto = data.subject_auto ? ' · auto' : '';
                    parts.push(`Ficha detectada: ${data.subject}${auto}`);
                }
                if (data.curso) parts.push(`Curso: ${data.curso}`);
                if (data.orientacoes_used && data.orientacoes_used.length) {
                    const items = data.orientacoes_used.map(o => `${o.tipo}: ${o.title}`);
                    parts.push(`Orientações: ${items.join(', ')}`);
                }
                parts.push(`Modelo: ${data.provider}/${data.model}`);
                appendBadge(messageContent, '📋 ' + parts.join(' | '), 'info');
            }
        });

        messageContent.innerHTML = renderMarkdown(fullText);
        if (resultEvent) addAnalysisControls(messageEl, resultEvent);
    } catch (e) {
        messageContent.innerHTML = `<div class="error-box">
            <span class="error-icon">⚠️</span>
            <div class="error-body">
                <div class="error-title">Erro na análise</div>
                <div class="error-msg">${escapeHtml(e.message)}</div>
            </div>
        </div>`;
    } finally {
        const typing = messageEl.querySelector('.typing-indicator');
        if (typing) typing.remove();
        isStreaming = false;
        sendBtn.disabled = false;
        scrollToBottom();
    }
}

async function streamSSE(res, messageContent, onEvent) {
    if (!res.ok) throw new Error(`Erro HTTP ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let fullText = '';
    let completed = false;
    function consume(line) {
        if (!line.startsWith('data:')) return;
        let data;
        try { data = JSON.parse(line.slice(5).trim()); }
        catch (_) { throw new Error('Evento inválido recebido do servidor'); }
        if (data.type === 'error') throw new Error(data.message || 'Análise não concluída');
        if (data.type === 'done') completed = true;
        if (data.type === 'token') {
            fullText += data.content;
            messageContent.innerHTML = renderMarkdown(fullText);
            scrollToBottom();
        }
        if (onEvent) onEvent(data);
    }
    try {
        while (true) {
            const { done, value } = await reader.read();
            buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop();
            for (const line of lines) consume(line);
            if (done) break;
        }
        if (buffer.trim()) consume(buffer);
        if (!completed) throw new Error('Conexão interrompida antes da conclusão');
        return fullText;
    } finally {
        await reader.cancel();
        reader.releaseLock();
    }
}

function addAnalysisControls(parent, event) {

    const labels = {de_acordo: 'OK', nao_conforme: 'Não OK',
        nao_verificavel: 'Não foi possível verificar'};
    const names = {identificacao: 'Identificação', ementa: 'Ementa', justificativa: 'Justificativa',
        objetivos: 'Objetivos', programa: 'Programa', metodologia: 'Metodologia', avaliacao: 'Avaliação', bibliografia: 'Bibliografia'};
    const box = document.createElement('details');
    box.className = 'analysis-review';
    box.innerHTML = '<summary>Conferir fontes e registrar revisão</summary><div class="review-actions"></div>' +
        '<label>Seção <select class="review-section"></select></label>' +
        '<label>Resultado revisado <select class="review-label"></select></label>' +
        '<label>Justificativa <textarea class="review-comment" maxlength="10000" placeholder="Descreva a correção e a evidência"></textarea></label>' +
        '<button class="btn review-submit">Salvar revisão</button><p class="review-status" role="status"></p>';
    const section = box.querySelector('.review-section');
    for (const key of Object.keys(event.result.sections)) section.add(new Option(names[key] || key, key));
    const label = box.querySelector('.review-label');
    for (const [key, text] of Object.entries(labels)) label.add(new Option(text, key));
    const refresh = () => { label.value = event.result.sections[section.value].label; };
    section.addEventListener('change', refresh); refresh();
    const status = box.querySelector('.review-status');
    const actions = box.querySelector('.review-actions');
    for (const [text, suffix, extension] of [['Baixar documento original', '/document', 'original'], ['Exportar análise e fontes', '', 'json']]) {
        const button = document.createElement('button'); button.className = 'btn'; button.textContent = text;
        button.onclick = async () => {
            try {
                const response = await apiFetch(`${API}/api/analyses/${event.analysis_id}${suffix}`);
                if (!response.ok) throw new Error('Não foi possível obter o arquivo');
                const blob = await response.blob();
                const link = document.createElement('a'); link.href = URL.createObjectURL(blob);
                const disposition = response.headers.get('Content-Disposition') || '';
                const filename = disposition.match(/filename="?([^";]+)/);
                link.download = filename ? filename[1] : `analise-${event.analysis_id}.${extension}`;
                link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 1000);
            } catch (e) { status.textContent = e.message; }
        };
        actions.appendChild(button);
    }
    const save = box.querySelector('.review-submit');
    save.onclick = async () => {
        const comment = box.querySelector('.review-comment').value.trim();
        if (!comment) { status.textContent = 'Informe a justificativa da revisão.'; return; }
        save.disabled = true;
        try {
            const response = await apiFetch(`${API}/api/analyses/${event.analysis_id}/reviews`, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({section: section.value, label: label.value, comment}),
            });
            const body = await response.json();
            if (!response.ok) throw new Error(body.error || 'Falha ao salvar');
            status.textContent = 'Revisão salva. O resultado original foi preservado para comparação.';
        } catch (e) { status.textContent = e.message; }
        finally { save.disabled = false; }
    };
    parent.appendChild(box);
}

function appendBadge(messageContent, text, variant = '') {
    const badge = document.createElement('div');
    badge.className = variant ? `rag-badge ${variant}` : 'rag-badge';
    badge.textContent = text;
    messageContent.parentElement.insertBefore(badge, messageContent);
}

async function loadFichas() {
    try {
        const res = await apiFetch(`${API}/api/fichas`);
        const data = await res.json();
        if (data.fichas && data.fichas.length > 0) {
            fichaList.innerHTML = '';
            data.fichas.forEach(f => {
                const card = document.createElement('div');
                card.className = 'ficha-card';
                card.innerHTML = `
                    <div class="ficha-card-info">
                        <div class="ficha-card-subject">${escapeHtml(f.subject)}</div>
                        <div class="ficha-card-meta">
                            <span>📄 ${escapeHtml(f.filename)}</span>
                            <span>${f.chunks} chunks</span>
                        </div>
                    </div>
                    <button class="ficha-card-delete" data-subject="${escapeHtml(f.subject)}" title="Excluir">🗑️</button>
                `;
                card.querySelector('.ficha-card-delete').addEventListener('click', () => {
                    deleteFicha(f.subject);
                });
                fichaList.appendChild(card);
            });
        } else {
            fichaList.innerHTML = '<div class="ficha-empty">Nenhuma ficha cadastrada ainda.</div>';
        }
    } catch (e) {
        console.error('Falhou ao carregar fichas:', e);
    }
}

async function submitFicha() {
    const subject = fichaSubject.value.trim();
    const file = fichaFile.files[0];
    if (!subject || !file) return;

    fichaSubmitBtn.disabled = true;
    fichaSubmitBtn.textContent = 'Cadastrando...';

    const formData = new FormData();
    formData.append('file', file);
    formData.append('subject', subject);

    try {
        const res = await apiFetch(`${API}/api/fichas`, { method: 'POST', body: formData });
        const data = await res.json();
        if (data.success) {
            addSystemMessage(`✓ ${data.message}`, 'success');
            fichaSubject.value = '';
            fichaFile.value = '';
            fichaSelectedFile.textContent = '';
            loadFichas();
        } else {
            addSystemMessage(`Erro: ${data.error}`, 'error');
        }
    } catch (e) {
        addSystemMessage(`Erro: ${e.message}`, 'error');
    }

    fichaSubmitBtn.textContent = 'Cadastrar Ficha';
    updateFichaSubmitState();
}

async function deleteFicha(subject) {
    if (!confirm(`Excluir a ficha de "${subject}"?`)) return;
    try {
        const res = await apiFetch(`${API}/api/fichas/${encodeURIComponent(subject)}`, { method: 'DELETE' });
        const data = await res.json();
        addSystemMessage(`✓ ${data.message || 'removida'}`, 'success');
        loadFichas();
    } catch (e) {
        addSystemMessage(`Erro: ${e.message}`, 'error');
    }
}

async function loadOrientacoes() {
    try {
        const res = await apiFetch(`${API}/api/orientacoes`);
        const data = await res.json();
        if (data.orientacoes && data.orientacoes.length > 0) {
            orientacaoList.innerHTML = '';
            data.orientacoes.forEach(o => {
                const card = document.createElement('div');
                card.className = 'ficha-card';
                const tipoTag = o.tipo === 'faculdade' ? '🏛️ faculdade' : `🎓 curso: ${o.curso}`;
                card.innerHTML = `
                    <div class="ficha-card-info">
                        <div class="ficha-card-subject">${escapeHtml(o.title)}</div>
                        <div class="ficha-card-meta">
                            <span>${escapeHtml(tipoTag)}</span>
                            <span>📄 ${escapeHtml(o.filename)}</span>
                            <span>${o.chunks} chunks</span>
                        </div>
                    </div>
                    <button class="ficha-card-delete" data-id="${escapeHtml(o.id)}" title="Excluir">🗑️</button>
                `;
                card.querySelector('.ficha-card-delete').addEventListener('click', () => {
                    deleteOrientacao(o.id, o.title);
                });
                orientacaoList.appendChild(card);
            });
        } else {
            orientacaoList.innerHTML = '<div class="ficha-empty">Nenhuma orientação cadastrada ainda.</div>';
        }
    } catch (e) {
        console.error('Falhou ao carregar orientações:', e);
    }
}

async function submitOrientacao() {
    const title = orientacaoTitle.value.trim();
    const tipo = orientacaoTipo.value;
    const curso = orientacaoCurso.value.trim();
    const description = orientacaoDescription.value.trim();
    const file = orientacaoFile.files[0];

    if (!title || !file) return;
    if (tipo === 'curso' && !curso) {
        addSystemMessage('Curso é obrigatório quando tipo = curso', 'error');
        return;
    }

    orientacaoSubmitBtn.disabled = true;
    orientacaoSubmitBtn.textContent = 'Cadastrando...';

    const formData = new FormData();
    formData.append('file', file);
    formData.append('title', title);
    formData.append('tipo', tipo);
    if (curso) formData.append('curso', curso);
    if (description) formData.append('description', description);

    try {
        const res = await apiFetch(`${API}/api/orientacoes`, { method: 'POST', body: formData });
        const data = await res.json();
        if (data.success) {
            addSystemMessage(`✓ Orientação "${title}" cadastrada`, 'success');
            orientacaoTitle.value = '';
            orientacaoCurso.value = '';
            orientacaoDescription.value = '';
            orientacaoFile.value = '';
            orientacaoSelectedFile.textContent = '';
            loadOrientacoes();
        } else {
            addSystemMessage(`Erro: ${data.error}`, 'error');
        }
    } catch (e) {
        addSystemMessage(`Erro: ${e.message}`, 'error');
    }

    orientacaoSubmitBtn.textContent = 'Cadastrar Orientação';
    updateOrientacaoSubmitState();
}

async function deleteOrientacao(id, title) {
    if (!confirm(`Excluir a orientação "${title}"?`)) return;
    try {
        await apiFetch(`${API}/api/orientacoes/${encodeURIComponent(id)}`, { method: 'DELETE' });
        addSystemMessage(`✓ Orientação removida`, 'success');
        loadOrientacoes();
    } catch (e) {
        addSystemMessage(`Erro: ${e.message}`, 'error');
    }
}

async function clearChat() {
    try {
        await apiFetch(`${API}/api/clear`, { method: 'POST' });
        chatArea.innerHTML = '';
        showWelcome();
        addSystemMessage('Chat limpo', 'success');
    } catch (e) {
        addSystemMessage('Erro ao limpar chat', 'error');
    }
}

function addMessage(role, content, streaming = false) {
    const msgEl = document.createElement('div');
    msgEl.className = `message message-${role}`;

    const avatar = role === 'user' ? '👤' : '🤖';
    const label = role === 'user' ? 'Você' : 'Assistente';

    const contentHtml = content ? renderMarkdown(content) : '';
    const typingHtml = streaming
        ? '<div class="typing-indicator"><span></span><span></span><span></span></div>'
        : '';

    msgEl.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-body">
            <div class="message-role">${label}</div>
            <div class="message-content">${contentHtml}${typingHtml}</div>
        </div>
    `;

    chatArea.appendChild(msgEl);
    scrollToBottom();

    return {
        messageContent: msgEl.querySelector('.message-content'),
        messageEl: msgEl,
    };
}

function addSystemMessage(text, type = '') {
    const el = document.createElement('div');
    el.className = 'system-message';
    el.innerHTML = `<span class="system-message-content ${type}">${escapeHtml(text)}</span>`;
    chatArea.appendChild(el);
    scrollToBottom();
}

function showWelcome() {
    const welcomeEl = document.createElement('div');
    welcomeEl.id = 'welcome';
    welcomeEl.className = 'welcome';
    welcomeEl.innerHTML = `
        <div class="welcome-icon">🤖</div>
        <h2>Agente de Análise de Planos de Ensino</h2>
        <p>Cadastre fichas + orientações, depois envie um plano pra análise estruturada de conformidade. Perguntas rápidas também são bem-vindas.</p>
        <div class="welcome-actions">
            <button class="welcome-chip">💡 O que você pode fazer?</button>
            <button class="welcome-chip">📋 Como cadastrar uma ficha?</button>
            <button class="welcome-chip" id="welcomeAnalyze">🔍 Analisar plano de ensino</button>
        </div>
    `;
    chatArea.appendChild(welcomeEl);

    welcomeEl.querySelectorAll('.welcome-chip').forEach(chip => {
        chip.addEventListener('click', () => {
            if (chip.id === 'welcomeAnalyze') {
                openAnalyzeModal();
            } else {

                chatInput.value = chip.textContent.replace(/^\s*\p{Extended_Pictographic}\s*/u, '').trim();
                autoResize();
                sendMessage();
            }
        });
    });
}

function scrollToBottom() {
    chatArea.scrollTop = chatArea.scrollHeight;
}

function renderMarkdown(text) {
    if (!text) return '';
    let html = escapeHtml(text);

    const tableExtract = extractTables(html);
    html = tableExtract.text;
    const tableBlocks = tableExtract.tables;

    html = html.replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) =>
        `<pre><code class="language-${lang}">${code.trim()}</code></pre>`);
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
    html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
    html = html.replace(/^### (.+)$/gm, '<h4>$1</h4>');
    html = html.replace(/^## (.+)$/gm, '<h3>$1</h3>');
    html = html.replace(/^# (.+)$/gm, '<h2>$1</h2>');
    html = html.replace(/^&gt; (.+)$/gm, '<blockquote>$1</blockquote>');
    html = html.replace(/^- (.+)$/gm, '<li>$1</li>');
    html = html.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
    html = html.replace(/^\d+\. (.+)$/gm, '<li>$1</li>');
    html = html.replace(/\n\n/g, '</p><p>');
    html = html.replace(/\n/g, '<br>');
    html = `<p>${html}</p>`;
    html = html.replace(/<p>\s*<\/p>/g, '');
    html = html.replace(/<p>\s*(<h[2-4]>)/g, '$1');
    html = html.replace(/(<\/h[2-4]>)\s*<\/p>/g, '$1');
    html = html.replace(/<p>\s*(<pre>)/g, '$1');
    html = html.replace(/(<\/pre>)\s*<\/p>/g, '$1');
    html = html.replace(/<p>\s*(<ul>)/g, '$1');
    html = html.replace(/(<\/ul>)\s*<\/p>/g, '$1');
    html = html.replace(/<p>\s*(<blockquote>)/g, '$1');
    html = html.replace(/(<\/blockquote>)\s*<\/p>/g, '$1');

    html = html.replace(/@TBL(\d+)@/g, (_, i) => tableBlocks[Number(i)] || '');
    html = html.replace(/<p>\s*(<table[\s\S]*?<\/table>)\s*<\/p>/g, '$1');
    html = html.replace(/<br>\s*(<table)/g, '$1');
    html = html.replace(/(<\/table>)\s*<br>/g, '$1');
    return html;
}

function extractTables(text) {
    const lines = text.split('\n');
    const out = [];
    const tables = [];
    const sepRe = /^\s*\|?\s*:?-{3,}:?(?:\s*\|\s*:?-{3,}:?)+\s*\|?\s*$/;
    let i = 0;
    while (i < lines.length) {
        const header = lines[i];
        const sep = lines[i + 1];
        if (header && sep !== undefined && /\|/.test(header) && sepRe.test(sep)) {
            const block = [header, sep];
            let j = i + 2;
            while (j < lines.length && /\|/.test(lines[j]) && lines[j].trim() !== '') {
                block.push(lines[j]);
                j++;
            }
            const idx = tables.length;
            tables.push(buildTable(block));
            out.push(`@TBL${idx}@`);
            i = j;
        } else {
            out.push(lines[i]);
            i++;
        }
    }
    return { text: out.join('\n'), tables };
}

function buildTable(blockLines) {
    const header = parseTableRow(blockLines[0]).map(renderTableCell);
    const rows = blockLines.slice(2).map((l) => parseTableRow(l).map(renderTableCell));
    let html = '<table class="md-table"><thead><tr>';
    for (const h of header) html += `<th>${h}</th>`;
    html += '</tr></thead><tbody>';
    for (const r of rows) {
        html += '<tr>';
        for (const c of r) html += `<td>${c}</td>`;
        html += '</tr>';
    }
    html += '</tbody></table>';
    return html;
}

function parseTableRow(line) {
    let s = line.trim();
    if (s.startsWith('|')) s = s.slice(1);
    if (s.endsWith('|')) s = s.slice(0, -1);
    const cells = [];
    let buf = '';
    for (let k = 0; k < s.length; k++) {
        const c = s[k];
        if (c === '\\' && s[k + 1] === '|') {
            buf += '|';
            k++;
        } else if (c === '|') {
            cells.push(buf.trim());
            buf = '';
        } else {
            buf += c;
        }
    }
    cells.push(buf.trim());
    return cells;
}

function renderTableCell(s) {
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*(.+?)\*/g, '<em>$1</em>');
    return s;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
