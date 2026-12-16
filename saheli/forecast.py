"""Blocked historical evaluation. Never infer household risk, gender or Saheli usage."""
from .core import check, db, export, quote, read, write
import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.optimize import minimize
from threadpoolctl import threadpool_limits

BASES=('annual','avg_4','avg_13','avg_26')
CANDIDATES=BASES+('pooled_glm','xgb','xgb_offset')
GAP=3
ALPHA=.10

def panel(path):
    with db() as c:
        df=c.execute(f"SELECT * FROM read_parquet({quote(path)}) ORDER BY week_start,area").df()
    check(not df.duplicated(['area','week_start']).any(),'Panel duplicates')
    check(np.array_equal(df.area.unique(),np.arange(1,78)), 'Area keys must span 1 to 77')
    check((df.target>=0).all() and (df.reports>=df.target).all(), 'Invalid report counts')
    idx=pd.DatetimeIndex(df.week_start.unique()).sort_values()
    check(len(df)==len(idx)*77 and (np.diff(idx.values)==np.timedelta64(7,'D')).all(),'Panel grid drift')
    return idx,{k:df[k].to_numpy(dtype=float).reshape(-1,77) for k in ('target','reports','weekend','night')}

def features(arr,dates,t):
    # t is the target week. No field is read from weeks t-3, t-2, t-1 or t.
    stop=t-GAP
    check(t>=55 and t<=len(dates),'Insufficient feature history')
    y=arr['target'][:stop]
    city=y.sum(axis=1)
    def vector(x):return np.full(y.shape[1],x)
    f={'annual':y[t-52],'last':y[-1],'lag_5':y[-2],'lag_6':y[-3]}
    for k in (4,8,13,26,52):
        segment=y[-k:]
        f['avg_'+str(k)]=segment.mean(0)
        f['sd_'+str(k)]=segment.std(0)
        f['city_'+str(k)]=vector(city[-k:].mean())
    f['share_change']=(f['avg_4']+1)/(f['avg_26']+1)
    f['season_ref']=y[t-54:t-49].mean(0)
    f['city_season_ref']=vector(city[t-54:t-49].mean())
    f['prior_zero_fraction']=(y[-13:]==0).mean(0)
    for k in (4,26):
        total=y[-k:].sum(0)
        f['all_'+str(k)]=arr['reports'][stop-k:stop].mean(0)
        for field in ('weekend','night'):
            f[field+'_'+str(k)]=arr[field][stop-k:stop].sum(0)/(1+total)
    for order in (1,2):
        angle=2*np.pi*order*(dates[0]+pd.Timedelta(weeks=t)).dayofyear/365.25
        f['sin'+str(order)]=vector(np.sin(angle))
        f['cos'+str(order)]=vector(np.cos(angle))
    return pd.DataFrame(f)

def design(arr,dates):
    return pd.concat([features(arr,dates,t).assign(origin=t) for t in range(55,len(dates))],ignore_index=True)

GLM_COLS=['sin1','cos1','sin2','cos2','share_change']
def exposure(x):
    return np.log(np.maximum(.1,.6*x.avg_26.to_numpy()+.4*x.avg_52.to_numpy()))

def glm_matrix(x):
    return np.column_stack([np.ones(len(x)),x[GLM_COLS].to_numpy()])

def fit(x,y):
    a=glm_matrix(x);offset=exposure(x)
    def obj(b):
        z=a@b+offset
        mu=np.exp(z)
        return float((mu-y*z).sum()+2*b@b),a.T@(mu-y)+4*b
    result=minimize(obj,np.zeros(a.shape[1]),jac=True,method='L-BFGS-B',bounds=[(-1,1)]*a.shape[1])
    check(result.success,'GLM failed to converge')
    models={'pooled_glm':result.x}
    for name in ('xgb','xgb_offset'):
        d=xgb.DMatrix(x,label=y,base_margin=offset if name=='xgb_offset' else None,nthread=2)
        models[name]=xgb.train(dict(objective='count:poisson',eta=.06,max_depth=3,min_child_weight=25,
                                    tree_method='hist',seed=46,nthread=2,reg_lambda=5),d,num_boost_round=115)
    return models

def predict(m,x):
    out={k:x[k].to_numpy() for k in BASES}
    out['pooled_glm']=np.exp(exposure(x)+glm_matrix(x)@m['pooled_glm'])
    for k in ('xgb','xgb_offset'):
        d=xgb.DMatrix(x,base_margin=exposure(x) if k=='xgb_offset' else None,nthread=2)
        out[k]=m[k].predict(d).astype(float)
    return out

def scores(y,p):
    err=p-y
    return dict(mae=float(np.abs(err).mean()),rmse=float(np.sqrt(np.mean(err**2))),
                wape=float(np.abs(err).sum()/y.sum()),bias=float(err.mean()))

def block_delta(a,b,seed=643):
    diff=(a-b).reshape(-1,77).mean(1)
    n=len(diff)
    starts=np.random.default_rng(seed).integers(0,n,size=(3000,(n+3)//4))
    ix=((starts[:,:,None]+np.arange(4))%n).reshape(len(starts),-1)[:,:n]
    return [float(v) for v in np.quantile(diff[ix].mean(1),[.025,.975])]

def shap_table(model,x):
    d=xgb.DMatrix(x,nthread=2)
    contributions=model.predict(d,pred_contribs=True)
    margin=model.predict(d,output_margin=True)
    error=float(np.max(np.abs(contributions.sum(axis=1)-margin)))
    check(error<1e-4,'SHAP contributions failed margin identity')
    importance=pd.Series(np.abs(contributions[:,:-1]).mean(0),index=x.columns).sort_values(ascending=False)
    return {k:float(v) for k,v in importance.items()},error

def run(folder,output):
    with threadpool_limits(limits=2):
        return evaluate(folder,output)

def evaluate(folder,output):
    output.mkdir(parents=True,exist_ok=True)
    dates,arr=panel(folder/'weeks.parquet')
    table=design(arr,dates)
    o=table.pop('origin').to_numpy()
    labels=arr['target'][55:].ravel()
    check(np.isfinite(table.values).all(),'Nonfinite features')
    hold=len(dates)-26
    cal=hold-3-12
    tune_end=cal-3
    check(tune_end-24>55,'Not enough weeks for validation')
    folds=[]
    for start in range(tune_end-24,tune_end,8):
        train=o<start-GAP
        test=(o>=start)&(o<start+8)
        m=fit(table[train],labels[train])
        pred=predict(m,table[test])
        folds.append(dict(start=str(dates[start].date()),end=str(dates[start+7].date()),
                     last_label=str(dates[start-GAP-1].date()),
                     mae={k:scores(labels[test],v)['mae'] for k,v in pred.items()}))
    means={k:float(np.mean([f['mae'][k] for f in folds])) for k in CANDIDATES}
    winner=min(CANDIDATES,key=means.get)
    reference=min(BASES,key=means.get)
    frozen=dict(winner=winner,reference=reference,folds=folds,validation_mae=means,
                train_until=str(dates[tune_end-1].date()),calibration_start=str(dates[cal].date()),
                calibration_end=str(dates[hold-4].date()),holdout_start=str(dates[hold].date()),
                holdout_end=str(dates[-1].date()),features=list(table.columns))
    write(output/'selection.json',frozen)
    train=o<tune_end
    m=fit(table[train],labels[train])
    for k in ('xgb','xgb_offset'):m[k].save_model(output/(k+'.ubj'))
    write(output/'glm.json',{'features':['intercept']+GLM_COLS,'weights':m['pooled_glm'].tolist()})
    calibration=(o>=cal)&(o<hold-GAP)
    p=predict(m,table[calibration])[winner]
    residual=np.abs(labels[calibration]-p)/np.sqrt(p+1)
    q=float(np.sort(residual)[int(np.ceil((len(residual)+1)*(1-ALPHA)))-1])
    final=o>=hold
    x=table[final];y=labels[final]
    preds=predict(m,x)
    metrics={k:scores(y,v) for k,v in preds.items()}
    p=preds[winner]
    lower=np.maximum(0,p-q*np.sqrt(p+1));upper=p+q*np.sqrt(p+1)
    covered=(y>=lower)&(y<=upper)
    coverage=float(covered.mean())
    deltas={k:dict(gain_pct=100*(1-metrics[winner]['mae']/metrics[k]['mae']),
                   delta_ci=block_delta(np.abs(y-p),np.abs(y-preds[k]))) for k in BASES}
    tier=np.select([x.avg_26<5,x.avg_26<15],['low','middle'],default='high')
    segments={k:{'n':int((tier==k).sum()),'coverage':float(covered[tier==k].mean()),
                  **scores(y[tier==k],p[tier==k])} for k in ['low','middle','high'] if (tier==k).any()}
    shap,additivity=shap_table(m['xgb'],x)
    decision='shadow evaluation' if deltas[reference]['delta_ci'][1]<0 and coverage>=.85 else 'keep historical baseline'
    result=frozen|dict(test=metrics,deltas=deltas,coverage=coverage,mean_width=float((upper-lower).mean()),
             n_test=len(y),calibration_n=len(residual),q=q,segments=segments,shap=shap,shap_error=additivity,
             decision=decision,feature_count=len(x.columns),training_rows=int(train.sum()))
    weekly=pd.DataFrame({'week':dates[hold:].strftime('%Y-%m-%d'),
           'actual':y.reshape(-1,77).sum(1),'estimate':p.reshape(-1,77).sum(1),
           'reference':preds[reference].reshape(-1,77).sum(1),
           'mae':np.abs(y-p).reshape(-1,77).mean(1),
           'ref_mae':np.abs(y-preds[reference]).reshape(-1,77).mean(1),
           'coverage':covered.reshape(-1,77).mean(1)})
    weekly.to_csv(output/'backtest.csv',index=False)
    with db() as c:
        predictions=pd.DataFrame({'week':np.repeat(dates[hold:],77),'area':np.tile(np.arange(1,78),26),
                           'actual':y,'lo':lower,'hi':upper,**preds})
        c.register('predictions',predictions)
        export(c,'SELECT * FROM predictions',output/'predictions.parquet')
    write(output/'metrics.json',result)
    return result

def rescore(folder,output):
    selection=read(output/'selection.json')
    dates,arr=panel(folder/'weeks.parquet')
    m={'pooled_glm':np.array(read(output/'glm.json')['weights'])}
    for k in ('xgb','xgb_offset'):
        m[k]=xgb.Booster(params={'nthread':2})
        m[k].load_model(output/(k+'.ubj'))
    x=features(arr,dates,len(dates)-1)
    check(list(x)==selection['features'],'Model feature schema drift')
    name=selection['winner']
    check(name in CANDIDATES,'Unknown model')
    with db() as c:
        expected=np.array(c.execute(f"SELECT {name} FROM read_parquet({quote(output/'predictions.parquet')}) WHERE week=(SELECT max(week) FROM read_parquet({quote(output/'predictions.parquet')})) ORDER BY area").fetchall()).ravel()
    check(np.allclose(predict(m,x)[name],expected),'Serialized prediction mismatch')
