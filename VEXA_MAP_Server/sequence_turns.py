"""Experimental exact matcher for *resolved* directed node paths, not OSM relation parsing.
A compact prefix state keeps histories distinct without copying route history per search state.
Only single-path ONLY rules are supported; ambiguous way identities must be resolved upstream.
"""
from collections import deque

class SequenceTurns:
    MAX_RULES=1024
    MAX_NODES=64
    MAX_STATES=8192
    def __init__(self,rules):
        self.children=[{}];self.fail=[0];self.no=[False];self.required=[None];self.conflict=[False]
        for count,(kind,path) in enumerate(rules,1):
            if count>self.MAX_RULES:raise ValueError('sequence rule budget')
            if kind not in ('no','only') or not 3<=len(path)<=self.MAX_NODES or any(type(n) is not int or not -(2**63)<=n<2**63 for n in path) or any(a==b for a,b in zip(path,path[1:])):raise ValueError('invalid resolved sequence')
            state=0
            for i,node in enumerate(path):
                if kind=='only' and i>=2:self._require(state,node)
                if node not in self.children[state]:
                    if len(self.children)>=self.MAX_STATES:raise ValueError('sequence state budget')
                    self.children[state][node]=len(self.children);self.children.append({});self.fail.append(0);self.no.append(False);self.required.append(None);self.conflict.append(False)
                state=self.children[state][node]
            if kind=='no':self.no[state]=True
        q=deque(self.children[0].values())
        while q:
            state=q.popleft();fallback=self.fail[state]
            self.no[state] |= self.no[fallback]
            self.conflict[state] |= self.conflict[fallback]
            if self.required[fallback] is not None:self._require(state,self.required[fallback])
            for node,nxt in self.children[state].items():
                self.fail[nxt]=self._advance(fallback,node);q.append(nxt)
    def _require(self,state,node):
        if self.required[state] is not None and self.required[state]!=node:self.conflict[state]=True
        self.required[state]=node
    def _advance(self,state,node):
        while state and node not in self.children[state]:state=self.fail[state]
        return self.children[state].get(node,0)
    def start(self,node):return self._advance(0,node)
    def step(self,state,node):
        if self.conflict[state] or (self.required[state] is not None and self.required[state]!=node):return None
        nxt=self._advance(state,node)
        return None if self.no[nxt] else nxt
