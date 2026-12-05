"""R08-compatible fixed single-entity INR chart; not an extensible chart yet."""
CHART={
 '1100':('Bank / primary (mapping required)','asset','cash'), '1110':('Cash on hand','asset','cash'),
 '1120':('Unmapped bank movements','asset','clearing'), '1130':('Razorpay clearing','asset','clearing'),
 '1200':('Trade receivables','asset','ar'), '1210':('TDS receivable','asset','tax'), '1220':('GST input credit','asset','tax'),
 '1300':('Prepayments','asset','other'), '1500':('Fixed assets','asset','other'), '1590':('Accumulated depreciation','asset','other'),
 '2100':('Trade payables','liability','ap'), '2200':('Deferred service revenue','liability','deferred'),
 '2210':('Customer advances','liability','other'), '2220':('Customer refunds payable','liability','other'), '2300':('GST payable','liability','tax'), '2310':('TDS payable','liability','tax'),
 '2400':('Salary payable','liability','payroll'), '2410':('Payroll deductions pending classification','liability','clearing'),
 '2500':('Loans payable','liability','other'), '3100':('Capital','equity','other'), '3200':('Retained earnings','equity','other'),
 '4100':('Service revenue','income','revenue'), '4200':('Other income','income','other'),
 '5100':('Salary and earnings expense','expense','workforce'), '5110':('Reimbursement expense','expense','workforce'),
 '5200':('Operating expenses','expense','other'), '5300':('Payment gateway expenses','expense','other'),
 '5400':('Depreciation expense','expense','other'), '5500':('Interest expense','expense','other'), '5600':('Income tax expense','expense','other')}
CONTROL={'1120','1200','1210','1220','2200','2300','2310','2400','2410','1130','2100','2220'}


# Bounded additional INR bank slots; each is bound once to a reviewed account.
BANK_SLOTS=tuple(str(i) for i in range(1141,1145))
CHART.update({code:(f'Bank / additional {i} (mapping required)','asset','cash') for i,code in enumerate(BANK_SLOTS,1)})
CHART.update({'4210':('Gain on asset disposal','income','other'),'5410':('Loss on asset disposal','expense','other')})
CONTROL.update(BANK_SLOTS+('1500','1590','5400','4210','5410'))

# R14 reviewed payroll liabilities; no automatic statutory applicability/rates.
PAYROLL_COMPONENT_ACCOUNTS={'income_tax':'2421','epf':'2422','esi':'2423','professional_tax':'2424','other_reviewed':'2425'}
CHART.update({code:('Payroll / '+key.replace('_',' '),'liability','payroll') for key,code in PAYROLL_COMPONENT_ACCOUNTS.items()})
CHART['5120']=('Employer contributions expense','expense','workforce')
CONTROL.update(tuple(PAYROLL_COMPONENT_ACCOUNTS.values())+('5120',))
