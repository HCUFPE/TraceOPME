-- Cirurgias agendadas num período no AGHU (consulta somente leitura).
-- Usada pela aba Indicadores -> Programação para congelar a baseline semanal
-- (segunda a sexta) e detectar inclusões, saídas e trocas de pacientes.
-- Parâmetros:
--   $1 = data inicial (YYYY-MM-DD, segunda-feira)
--   $2 = data final   (YYYY-MM-DD, sexta-feira)
--   $3 = filtro de unidade ('' = todas; ex.: 'BLOCO CIRURGICO' ou 'HEMODINAMICA')
SELECT
  crg.seq AS codigo_cirurgia,
  crg."data" AS data_cirurgia,
  unf.seq AS codigo_unidade_funcional,
  unf.descricao AS descricao_unidade_funcional,
  LPAD(crg.sci_seqp::TEXT, 2, '0') AS sala,
  crg.dthr_inicio_cirg,
  pac.prontuario,
  pac.nome,
  (SELECT ee.nome_reduzido FROM agh.agh_especialidades ee WHERE ee.seq = crg.esp_seq) AS especialidade,
  COALESCE((
    SELECT ARRAY_AGG(pdt.ddt_seq || ' / ' || pdt.seqp || ' - ' || pci.descricao)
    FROM agh.pdt_descricoes ddt
    JOIN agh.pdt_procs pdt ON pdt.ddt_seq = ddt.seq
    JOIN agh.pdt_proc_diag_teraps dpt ON dpt.seq = pdt.dpt_seq
    JOIN agh.mbc_procedimento_cirurgicos pci ON dpt.pci_seq = pci.seq
    WHERE ddt.crg_seq = crg.seq
      AND dpt.ind_situacao = 'A'
  ),
  (
    SELECT ARRAY_AGG(epr.pci_seq || ' / ' || epr.esp_seq || ' - ' || pci.descricao)
    FROM agh.mbc_proc_esp_por_cirurgias epc
    JOIN agh.mbc_especialidade_proc_cirgs epr ON epc.epr_pci_seq = epr.pci_seq
      AND epc.epr_esp_seq = epr.esp_seq
    JOIN agh.mbc_procedimento_cirurgicos pci ON epr.pci_seq = pci.seq
    JOIN agh.agh_especialidades esp ON epr.esp_seq = esp.seq
    WHERE epc.crg_seq = crg.seq
      AND epc.ind_resp_proc = 'NOTA'
      AND pci.ind_situacao = 'A'
  ),
  (
    SELECT ARRAY_AGG(epr.pci_seq || ' / ' || epr.esp_seq || ' - ' || pci.descricao)
    FROM agh.mbc_proc_esp_por_cirurgias epc
    JOIN agh.mbc_especialidade_proc_cirgs epr ON epc.epr_pci_seq = epr.pci_seq
      AND epc.epr_esp_seq = epr.esp_seq
    JOIN agh.mbc_procedimento_cirurgicos pci ON epr.pci_seq = pci.seq
    JOIN agh.agh_especialidades esp ON epr.esp_seq = esp.seq
    WHERE epc.crg_seq = crg.seq
      AND epc.ind_resp_proc = 'AGND'
      AND pci.ind_situacao = 'A'
  ),
  (
    SELECT ARRAY_AGG(agt.epr_pci_seq || ' / ' || agt.epr_esp_seq || ' - ' || pci.descricao)
    FROM agh.mbc_agenda_procedimentos agt
    LEFT JOIN agh.mbc_procedimento_cirurgicos pci ON agt.epr_pci_seq = pci.seq
    WHERE agt.agd_seq = agd.seq
  )) AS procedimentos,
  (
    SELECT puc.ind_funcao_prof || ': ' || pes.nome
    FROM agh.mbc_prof_cirurgias pcg
    JOIN agh.mbc_prof_atua_unid_cirgs puc ON pcg.puc_ser_matricula = puc.ser_matricula
      AND pcg.puc_ser_vin_codigo = puc.ser_vin_codigo
      AND pcg.puc_unf_seq = puc.unf_seq
      AND pcg.puc_ind_funcao_prof = puc.ind_funcao_prof
    JOIN agh.rap_servidores ser ON puc.ser_matricula = ser.matricula
      AND puc.ser_vin_codigo = ser.vin_codigo
    JOIN agh.rap_pessoas_fisicas pes ON ser.pes_codigo = pes.codigo
    WHERE pcg.crg_seq = crg.seq
      AND puc.ind_funcao_prof IN ('MPF', 'MCO', 'MAX', 'OPF')
      AND pcg.ind_responsavel = 'S'
    ORDER BY (puc.ind_funcao_prof, ser.vin_codigo, ser.matricula, pes.nome, pes.nome_usual) DESC
    LIMIT 1
  ) AS medicos
FROM agh.mbc_cirurgias crg
JOIN agh.mbc_agendas agd ON crg.agd_seq = agd.seq
LEFT JOIN agh.aip_pacientes pac ON crg.pac_codigo = pac.codigo
JOIN agh.agh_unidades_funcionais unf ON crg.unf_seq = unf.seq
WHERE crg.situacao <> 'CANC'
  AND crg."data" BETWEEN $1::date AND $2::date
  AND ($3 = '' OR unf.descricao ILIKE '%' || $3 || '%')
ORDER BY crg."data", crg.sci_seqp, crg.dthr_inicio_cirg, crg.seq;
