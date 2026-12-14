"""Training entitlements shared by navigation and HTTP request checks."""
import json,re
from functools import lru_cache
from pathlib import Path

ROOT=Path(__file__).resolve().parent/'app/training'
COURSES={
    'optical-cable': 'Оптический кабель',
    'optical-closures': 'Оптические муфты',
    'optical-crosses': 'Оптические кроссы',
    'twisted-pair': 'Витая пара',
    'suspension-hardware': 'Арматура для подвеса',
}
INTRO_TITLE='Вводный курс, кейсы, памятки и Битрикс24'
INTRO='training'
SIMULATOR='training:simulator'
COURSE_KEYS=tuple('training:'+slug for slug in COURSES)
MATERIALS=(INTRO,*COURSE_KEYS,SIMULATOR)
SECTIONS=[(INTRO,INTRO_TITLE),*zip(COURSE_KEYS,COURSES.values()),(SIMULATOR,'Тренажёр «Собери сеть»')]
SHARED={'/training/training.css','/training/training.js'}
INTRO_FILES={'/training/chat-guide.css'}
ASSET_URL=re.compile(r'/training/assets/[a-zA-Z0-9._/-]+')

def has_any(permissions):
    return any(permissions.get(key) for key in MATERIALS)

def grant_legacy_courses(permissions, overrides):
    """Preserve courses for accounts with the old all-training grant."""
    if overrides.get(INTRO) is True and not any(key in overrides for key in COURSE_KEYS):
        permissions.update(dict.fromkeys(COURSE_KEYS,True))

@lru_cache(maxsize=1)
def asset_owners():
    files={INTRO:['index.html','beginner.json'],SIMULATOR:['network-builder.html']}
    files.update({key:[slug+'/index.html',slug+'/course.json',slug+'/course.js']
                  for slug,key in zip(COURSES,COURSE_KEYS)})
    owners={}
    for key,names in files.items():
        for name in names:
            source=ROOT/name
            if source.is_file():
                for url in ASSET_URL.findall(source.read_text(encoding='utf-8')):
                    owners.setdefault(url,set()).add(key)
    return owners

def allowed(path,user):
    if user.get('role')=='admin':
        return True
    permissions=user.get('permissions',{})
    intro=permissions.get('trainingIntro',permissions.get(INTRO,False))
    if path=='/training/network-builder.html':
        return bool(permissions.get(SIMULATOR))
    if path=='/training/index.html' or path in INTRO_FILES:
        return bool(intro)
    if path in ('/training','/training/courses.json','/training/beginner.json') or path in SHARED:
        return bool(permissions.get(INTRO))
    if path.startswith('/training/assets/'):
        return any(intro if key==INTRO else permissions.get(key) for key in asset_owners().get(path,()))
    slug=path.split('/')[2]
    return slug in COURSES and bool(permissions.get('training:'+slug))

def catalog(permissions):
    items=json.loads((ROOT/'courses.json').read_text(encoding='utf-8'))
    return [course for course in items if permissions.get('training:'+course['slug'])]

def beginner(permissions):
    guides=json.loads((ROOT/'beginner.json').read_text(encoding='utf-8'))
    return {slug:guide for slug,guide in guides.items() if permissions.get('training:'+slug)}
