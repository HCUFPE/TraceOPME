// v18.61 — pilha de notificações no canto inferior direito.
//
// Camila (02/12/2026): "e se possível aparecer na tela aqueles avisos de
// notificação (que vai se empilhando na tela no canto inferior direito)?"
//
// É diferente do `stores/aviso`, que mostra UMA faixa no topo, ligada à ação
// que a pessoa acabou de fazer. Aqui é o contrário: chega sozinho, pode vir
// mais de um, e some sozinho depois de um tempo.
import { defineStore } from 'pinia';

export interface Notificacao {
  id: number;
  titulo: string;
  texto: string;
  link?: string;
  /** Quando `0`, fica na tela até a pessoa fechar. */
  segundos: number;
}

const MAXIMO = 5;          // mais do que isso vira muro; o mais antigo sai
let proximo = 1;

export const useNotificacaoStore = defineStore('notificacoes', {
  state: () => ({ itens: [] as Notificacao[] }),
  actions: {
    mostrar(n: Omit<Notificacao, 'id' | 'segundos'> & { segundos?: number }) {
      const item: Notificacao = { id: proximo++, segundos: 12, ...n };
      this.itens.push(item);
      while (this.itens.length > MAXIMO) this.itens.shift();
      if (item.segundos > 0) {
        window.setTimeout(() => this.fechar(item.id), item.segundos * 1000);
      }
      return item.id;
    },
    fechar(id: number) {
      this.itens = this.itens.filter((i) => i.id !== id);
    },
    limpar() {
      this.itens = [];
    },
  },
});
