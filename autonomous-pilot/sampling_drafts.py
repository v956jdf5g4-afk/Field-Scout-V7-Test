"""Owner-only, read-only experimental first-visit sampling draft.
Only an explicitly authorized visit's CURRENT geometry may be proposed. No permission,
assignment, existing-site changes, live field data or route instructions are created.
"""
from private_registry import FORMAT,validate_manifest,valid_id,timestamp,digest
from sample_layout import candidates


def build_draft(registry,allowed,visit_id,count,seed,due,radius_m=15,spacing_m=40):
    if not valid_id(visit_id) or visit_id not in allowed:raise ValueError('Unknown or unauthorized visit')
    if not valid_id(seed):raise ValueError('Explicit seed required')
    timestamp(due)
    registry.verify()
    # Read a consistent snapshot of the complete same-year current geometry set.
    basis=registry.assignment_bundle([visit_id])['assignments'][0]
    v=basis['visit'];f=basis['field'];year=f['year']
    import datetime
    if datetime.datetime.fromtimestamp(timestamp(due),datetime.timezone.utc).year!=year:raise ValueError('Draft date must be in selected crop year')
    fields={}
    with registry.db() as db:
        db.execute('BEGIN')
        for row in db.execute('SELECT id FROM snapshots ORDER BY rowid'):
            for g in registry._snapshot(db,row['id'])['fields']:
                if g['year']==year:fields[g['id']]=g
    if fields.get(f['id'])!=f:raise ValueError('Selected visit is not on the current geometry; review current assignment scope')
    layout=candidates(f,list(fields.values()),count,seed,radius_m=radius_m,minimum_spacing_m=spacing_m)
    result={'format':'field-scout-sampling-draft-v1','basis_visit':visit_id,'basis_snapshot_sha256':basis['snapshotSha256'],'layout':layout,'draft_visit':None,'warning':'Experimental sampling layout only. Review coverage and access hazards. Keep existing visits; no assignment or entry clearance changed.'}
    if layout['status']!='candidate_only':return result
    key=digest([layout,due])[:24]
    draft={'id':'LAYOUT-'+key,'fieldId':f['id'],'year':year,'geometryVersion':f['geometryVersion'],'crop':f['crop'],'due':due,'safe':False,'entryValidUntil':None,'clearanceSource':None,'sites':layout['candidate_sites']}
    manifest={'format':FORMAT,'snapshotId':'LAYOUT-'+key,'mode':'synthetic-only','fields':list(fields.values()),'visits':[draft]}
    # Validate against complete current set, but never return unrelated geometry.
    validate_manifest(manifest)
    result['draft_visit']=draft
    return result
