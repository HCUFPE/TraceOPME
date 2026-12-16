-- Cirurgias do dia no AGHU (consulta de leitura, fornecida pela Camila em 29/11/2026).
-- As colunas saem com os mesmos nomes do export do AGHU, de propósito: assim o
-- resultado entra pelo mesmo caminho da agenda em CSV (atendimentos.ALIASES).
-- Parâmetros: $1 = data (YYYY-MM-DD) · $2 = unidade ('' = todas).
SELECT
crg.seq AS codigo_cirurgia,
unf.seq AS codigo_unidade_funcional,
unf.descricao AS descricao_unidade_funcional,
LPAD(crg.sci_seqp::TEXT, 2, '0') AS sala,
crg.dthr_inicio_cirg,
crg.dthr_fim_cirg,
crg.nro_agenda,
pac.prontuario,
pac.nome,
EXTRACT(YEAR FROM NOW()) - EXTRACT(YEAR FROM pac.dt_nascimento) AS idade,
pac.germe_multirresistente,
CASE pac.dt_ult_internacao IS NOT NULL
  WHEN TRUE THEN
    CASE
        WHEN (pac.dt_ult_alta IS NULL
          OR pac.dt_ult_alta < pac.dt_ult_internacao) THEN
        COALESCE('U: ' || (
          SELECT unf.andar || ' ' || unf.ind_ala
          FROM agh.agh_unidades_funcionais unf
          WHERE pac.unf_seq = unf.seq
        ), 'Q: ' || (
          SELECT numero || '.' || descricao
          FROM agh.ain_quartos qrt
          WHERE pac.qrt_numero = qrt.numero
        ), 'L: ' || pac.lto_lto_id)
    END
  END AS quarto_leito,
cnv.descricao AS convenio,
CASE agd.regime
  WHEN 'A' THEN 'Ambulatório'
  WHEN 'I' THEN 'Internação'
  WHEN 'H' THEN 'Hospital Dia'
  WHEN '9' THEN 'Internação até 72 horas'
END AS regime,
CASE agd.lado_cirurgia
  WHEN 'D' THEN 'Direito'
  WHEN 'E' THEN 'Esquerdo'
  WHEN 'B' THEN 'Bilateral'
  WHEN 'N' THEN 'Não se aplica'
END AS lado_cirurgia,
cid.codigo || ' - ' || cid.descricao AS diagnostico,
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
  SELECT
    ARRAY_AGG(CASE IRO.IND_REQUERIDO
    WHEN 'NOV' THEN
      '(Nova Solicitação de Material) ' || iro.SOLC_NOVO_MAT
    WHEN 'ADC' THEN
      '(Material Adicionado pelo Usuário) ' || mat.CODIGO || ' - ' || mat.NOME
    ELSE
      '(ROMP ' || iph.COD_TABELA || ')' || CASE WHEN COALESCE(MAT.CODIGO, -1) = - 1 THEN
        ' ' || IPH.DESCRICAO
      ELSE
        ' | ' || MAT.CODIGO || ' - ' || MAT.NOME
      END
    END)
  FROM
    AGH.MBC_AGENDAS AGD2
    JOIN AGH.MBC_REQUISICAO_OPMES ROP ON ROP.AGD_SEQ = AGD2.SEQ
    JOIN AGH.MBC_ITENS_REQUISICAO_OPMES IRO ON ROP.SEQ = IRO.ROP_SEQ
    LEFT JOIN AGH.MBC_MATERIAIS_ITEM_OPMES MIO ON IRO.SEQ = MIO.IRO_SEQ
      AND MIO.QTD_SOLC > 0
    LEFT JOIN AGH.SCO_MATERIAIS MAT ON MIO.MAT_CODIGO = MAT.CODIGO
    LEFT JOIN AGH.FAT_ITENS_PROCED_HOSPITALAR IPH ON IRO.IPH_PHO_SEQ = IPH.PHO_SEQ
      AND IRO.IPH_SEQ = IPH.SEQ
  WHERE
    AGD2.SEQ = agd.seq
    AND IRO.QTD_SOLC > 0
    AND IRO.IND_AUTORIZADO = 'S'
) AS opme,
(
  SELECT ARRAY_AGG(euu.descricao)
  FROM agh.mbc_equipamento_util_cirgs eqc
  JOIN agh.mbc_equipamento_cirurgicos euu ON eqc.euu_seq = euu.seq
  WHERE eqc.crg_seq = crg.seq
) AS equipamentos,
(
  SELECT ARRAY_AGG(csa.descricao || ' - ' || COALESCE(sha.quantidade, sha.qtde_ml) || CASE sha.qtde_ml IS NOT NULL WHEN TRUE THEN 'ML' END)
  FROM agh.mbc_solic_hemo_cirg_agendadas sha
  JOIN agh.abs_componentes_sanguineos csa ON sha.csa_codigo = csa.codigo
  WHERE sha.crg_seq = crg.seq
) AS componentes_sanguineos,
(
  SELECT tan.seq || ' - ' || tan.descricao
  FROM agh.mbc_anestesia_cirurgias anc
  JOIN agh.mbc_tipo_anestesias tan ON anc.tan_seq = tan.seq
  WHERE anc.crg_seq = crg.seq
  LIMIT 1
) AS anestesia,
(
  SELECT ARRAY_AGG(nci.descricao)
  FROM agh.mbc_solicitacao_esp_exec_cirgs sec
  JOIN agh.mbc_necessidade_cirurgicas nci ON sec.nci_seq = nci.seq
  JOIN agh.agh_unidades_funcionais unf ON nci.unf_seq = unf.seq
  WHERE sec.crg_seq = crg.seq
) AS exames,
(
  SELECT ARRAY_AGG(nci.descricao || ' - ' || COALESCE(sec.descricao, ''))
  FROM agh.mbc_solicitacao_esp_exec_cirgs sec
  JOIN agh.mbc_necessidade_cirurgicas nci ON sec.nci_seq = nci.seq
  WHERE sec.crg_seq = crg.seq
  AND nci.unf_seq IS NULL
) AS solicitacao_especial,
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
) AS medicos,
(select ee.nome_reduzido from agh.agh_especialidades ee where ee.seq = crg.esp_seq) as especialidade,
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
  AND puc.ind_funcao_prof IN ('ANP', 'ANC', 'ANR')
  ORDER BY (puc.ind_funcao_prof, ser.vin_codigo, ser.matricula, pes.nome, pes.nome_usual) DESC
  LIMIT 1
) AS anestesista
FROM agh.mbc_cirurgias crg
JOIN agh.mbc_agendas agd ON crg.agd_seq = agd.seq
LEFT JOIN agh.mbc_agenda_diagnosticos adi ON adi.agd_seq = agd.seq
LEFT JOIN agh.agh_cids cid ON adi.cid_seq = cid.seq
LEFT JOIN agh.aip_pacientes pac ON crg.pac_codigo = pac.codigo
LEFT JOIN agh.agh_atendimentos atd ON crg.atd_seq = atd.seq
JOIN agh.fat_conv_saude_planos csp ON crg.csp_seq = csp.seq
AND crg.csp_cnv_codigo = csp.cnv_codigo
JOIN agh.fat_convenios_saude cnv ON crg.csp_cnv_codigo = cnv.codigo
JOIN agh.agh_unidades_funcionais unf on crg.unf_seq = unf.seq
WHERE crg.situacao <> 'CANC'
AND crg."data" = $1::date
AND ($2 = '' OR unf.descricao ILIKE '%' || $2 || '%')
ORDER BY crg.sci_seqp, crg.dthr_inicio_cirg, crg.dthr_fim_cirg;