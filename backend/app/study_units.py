"""Subject-neutral study units, original subquestion paths and union evidence statistics; no model calls."""
from collections import defaultdict
from hashlib import sha256
import re
import unicodedata
from .variant_policy import question_hash


def leaf_nodes(content,path=(),context=''):
    """Yield (zero-based path, leaf, inherited parent conditions) from content; paths never invent source children or split marks."""
    children=content.get('children') or []
    if not children:
        yield list(path),content,context
    else:
        for index,child in enumerate(children):
            yield from leaf_nodes(child,(*path,index),context+'\n'+content.get('stem',''))


def point_ids(content,points):
    """Resolve content's exact course names/explicit aliases against points; return IDs without semantic synonym guesses."""
    names={name.strip() for name in content.get('knowledge',[])}
    return {p['id'] for p in points if names.intersection([p['name'],*p.get('aliases',[])])}


def label_key(name):
    """Normalize name for reversible display grouping only; remove Chinese possessives/punctuation, never claim conceptual equivalence."""
    return re.sub(r'[^\w\s]','',unicodedata.normalize('NFKC',name).casefold().replace('的','')).strip()


def contains_topic(anchor,name):
    """Check informative anchor inside name with word boundaries for Latin terms; reject short generic anchors and oversized extensions."""
    if anchor==name:return True
    chinese=bool(re.search(r'[\u4e00-\u9fff]',anchor))
    if len(anchor)<(3 if chinese else 5) or len(anchor)/max(1,len(name))<.3:return False
    return anchor in name if chinese else bool(re.search(r'(?<!\w)'+re.escape(anchor)+r'(?!\w)',name))


def propose(points,questions):
    """Build reversible units from informative name anchors or complete-link co-occurrence; bound groups, reject bridge chains and never merge concept IDs."""
    seen=defaultdict(set)
    for question in questions:
        for _,leaf,_ in leaf_nodes(question['content']):
            fingerprint=question_hash(leaf)
            for key in point_ids(leaf,points):seen[key].add(fingerprint)
    groups=[];names={p['id']:p['name'] for p in points};keys={key:label_key(name) for key,name in names.items()}
    for point in sorted(points,key=lambda p:(len(keys[p['id']]),p['name'])):
        key=point['id'];matched=False
        for group in groups:
            if len(group)>=8:continue
            if contains_topic(keys[group[0]],keys[key]):
                group.append(key);matched=True;break
            compatible=True
            for other in group:
                common=seen[key]&seen[other]
                if len(common)<2 or len(common)/max(1,len(seen[key]|seen[other]))<.8:
                    compatible=False;break
            if compatible:group.append(key);matched=True;break
        if not matched:groups.append([key])
    return [{'id':sha256('|'.join(sorted(group)).encode()).hexdigest()[:16],
        'name':names[group[0]] if all(contains_topic(keys[group[0]],keys[key]) for key in group) else ' / '.join(names[key] for key in group)[:120], 'knowledge_ids':group,
        'families':[], 'basis':'name_or_cooccurrence' if len(group)>1 else 'single_point'} for group in groups]


def summarize(units,points,questions,documents,mappings):
    """Return current source-bound units, deduplicated evidence and explicit child roles; document revisions invalidate mappings and unknown score splits remain unknown."""
    docs={d['id']:d for d in documents};result=[]
    overrides={(m['question_id'],tuple(m['path'])):m for m in mappings}
    for unit in units:
        members=set(unit['knowledge_ids']);evidence=[];seen=set();paper_keys=set();years=set();known=0.;unknown=0;direct_count=0
        for question in questions:
            doc=docs.get(question.get('document_id'))
            if not doc:continue
            for path,leaf,parent in leaf_nodes(question['content']):
                labels=point_ids(leaf,points)
                mapping=overrides.get((question['id'],tuple(path)))
                if mapping and mapping['source_revision']!=doc['revision']:mapping=None
                roles=mapping.get('roles',{}) if mapping else {}
                direct={key for key in labels|set(roles) if roles.get(key)!='prerequisite'}
                assessed=bool(members.intersection(direct))
                if not members.intersection(labels|set(roles)):continue
                key=(doc.get('paper_key') or doc.get('sha256') or doc['id'],question_hash({**leaf,'stem':parent+'\n'+leaf.get('stem','')}))
                if key in seen:continue
                seen.add(key)
                if assessed:
                    direct_count+=1;paper_keys.add(key[0])
                    if doc.get('year'):years.add(doc['year'])
                score=leaf.get('score');other_units=bool(direct-members)
                if assessed:
                    if score is None:unknown+=1
                    else:known+=float(score)
                evidence.append({'question_id':question['id'],'path':path,'source_revision':doc['revision'],
                    'document_id':doc['id'],'filename':doc['filename'],'year':doc.get('year'),
                    'stem':leaf.get('stem',''),'parent_context':parent.strip(),'type':leaf.get('type'),
                    'score':score,'root_score':question['content'].get('score'),'directly_assessed':assessed,
                    'shared_score':assessed and other_units,'family_id':mapping.get('family_id') if mapping else None,
                    'knowledge':[{'id':key,'name':next(p['name'] for p in points if p['id']==key),
                        'role':roles.get(key,'unassigned')} for key in sorted(labels|set(roles))],
                    'source':leaf.get('source',{}),'confirmed':question.get('confirmed',False)})
        result.append({**unit,'evidence':evidence,'question_count':direct_count,'paper_count':len(paper_keys),
            'years':sorted(years),'known_coverage_score':round(known,2),'unknown_score_count':unknown,
            'shared_score_count':sum(e['shared_score'] for e in evidence)})
    return result
