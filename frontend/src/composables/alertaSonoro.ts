// v18.61 — o som e a voz do aviso de solicitação nova.
//
// Camila (02/12/2026): "Seria possível um alerta sonoro e se possível com uma
// frase 'Nova solicitação sala X, prontuário XXXX'?"
//
// DUAS COISAS QUE O NAVEGADOR IMPÕE, e que mandam no desenho daqui:
//
// 1. Som só toca depois que a pessoa clicou ou digitou alguma coisa na página.
//    É regra do navegador contra sites que tocam som sozinhos, e não há como
//    contornar. Por isso o áudio fica "destravado" no primeiro clique de cada
//    aba, e a tela mostra o aviso quando ainda está travado.
// 2. A voz do sistema pode demorar a carregar. A lista de vozes costuma vir
//    vazia na primeira chamada e só depois é preenchida, daí o `onvoiceschanged`.
import { ref } from 'vue';

const CHAVE_SOM = 'opme.alerta.som';
const CHAVE_VOZ = 'opme.alerta.voz';

export const somLigado = ref(ler(CHAVE_SOM, true));
export const vozLigada = ref(ler(CHAVE_VOZ, true));
/** O navegador ainda não deixou tocar som nesta aba. */
export const travado = ref(true);

function ler(chave: string, padrao: boolean): boolean {
  try {
    const v = localStorage.getItem(chave);
    return v === null ? padrao : v === '1';
  } catch {
    return padrao;          // aba anônima, armazenamento bloqueado…
  }
}

function gravar(chave: string, valor: boolean) {
  try { localStorage.setItem(chave, valor ? '1' : '0'); } catch { /* sem guardar */ }
}

export function definirSom(v: boolean) { somLigado.value = v; gravar(CHAVE_SOM, v); if (v) destravar(); }
export function definirVoz(v: boolean) { vozLigada.value = v; gravar(CHAVE_VOZ, v); if (v) destravar(); }

let contexto: AudioContext | null = null;

function abrirContexto(): AudioContext | null {
  try {
    contexto = contexto || new (window.AudioContext || (window as any).webkitAudioContext)();
    return contexto;
  } catch {
    return null;
  }
}

/** Tenta liberar o áudio. Só funciona dentro de um clique/tecla da pessoa. */
export function destravar() {
  const ctx = abrirContexto();
  if (!ctx) { travado.value = true; return; }
  ctx.resume().then(() => { travado.value = ctx.state !== 'running'; })
    .catch(() => { travado.value = true; });
  travado.value = ctx.state !== 'running';
}

/** Liga o destravamento ao primeiro clique ou tecla da aba. */
export function prepararDestravamento() {
  const uma = () => {
    destravar();
    window.removeEventListener('pointerdown', uma);
    window.removeEventListener('keydown', uma);
  };
  window.addEventListener('pointerdown', uma, { once: true });
  window.addEventListener('keydown', uma, { once: true });
  destravar();          // às vezes já está liberado (a pessoa navegou até aqui)
}

/** Dois toques curtos, subindo — diferente do bip de "a tela mudou". */
export function tocar() {
  if (!somLigado.value) return;
  const ctx = abrirContexto();
  if (!ctx || ctx.state !== 'running') { travado.value = true; return; }
  travado.value = false;
  [[880, 0], [1175, 0.18]].forEach(([hz, atraso]) => {
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.type = 'sine';
    o.frequency.value = hz;
    const t = ctx.currentTime + atraso;
    // sobe e desce o volume: sem isso o alto-falante estala no corte
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.14, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.16);
    o.connect(g); g.connect(ctx.destination);
    o.start(t); o.stop(t + 0.18);
  });
}

let vozes: SpeechSynthesisVoice[] = [];

function carregarVozes() {
  try {
    vozes = window.speechSynthesis?.getVoices?.() || [];
  } catch { vozes = []; }
}

export function prepararVozes() {
  if (!('speechSynthesis' in window)) return;
  carregarVozes();
  window.speechSynthesis.onvoiceschanged = carregarVozes;
}

function vozPortugues(): SpeechSynthesisVoice | undefined {
  if (!vozes.length) carregarVozes();
  return vozes.find((v) => /^pt[-_]BR/i.test(v.lang)) || vozes.find((v) => /^pt/i.test(v.lang));
}

/** Prontuário lido dígito a dígito: "2 2 4 2" entende-se; "vinte e dois mil..." não. */
export function soletrar(valor: string): string {
  return String(valor || '').split('').join(' ');
}

export function falar(frase: string) {
  if (!vozLigada.value || !frase) return;
  if (!('speechSynthesis' in window)) return;
  try {
    const f = new SpeechSynthesisUtterance(frase);
    const v = vozPortugues();
    if (v) f.voice = v;
    f.lang = v?.lang || 'pt-BR';
    f.rate = 0.95;
    f.volume = 1;
    window.speechSynthesis.speak(f);
  } catch { /* sem voz neste navegador */ }
}

export function calar() {
  try { window.speechSynthesis?.cancel(); } catch { /* nada */ }
}
