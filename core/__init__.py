"""Jarvis Core — implementação mínima da Fase 2 (Conversação).

Exports públicos para uso pelo Chat Gateway/CLI e por testes.
"""
from .contract import Solicitacao, Resposta, CONTRACT_VERSION
from .jarvis_core import JarvisCore, Interacao

__all__ = ["JarvisCore", "Interacao", "Solicitacao", "Resposta", "CONTRACT_VERSION"]
