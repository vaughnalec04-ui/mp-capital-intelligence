import test from 'node:test';
import assert from 'node:assert/strict';
import {serializeCSV,sourceLocation,safeUrl,esc} from '../app/static/ui.js';

test('credit amounts remain numeric while spreadsheet formula strings stay inert',()=>{
 const csv=serializeCSV(['Amount','Note'],[[125.5,'ordinary'],[-12.25,'=SUM(A1:A4)'],[0,'  +1+2'],[3,'line "quoted", detail']]);
 assert.match(csv,/\r\n-12\.25,"'=SUM\(A1:A4\)"/);
 assert.match(csv,/\r\n0,"'  \+1\+2"/);
 assert.match(csv,/"line ""quoted"", detail"/);
 assert.equal(csv.charCodeAt(0),0xfeff);
});
test('spreadsheet cell references cannot be confused with PDF page locators',()=>{
 const params=sourceLocation('Test ledger!G123, DP123, EE123','XLSX');
 assert.equal(params.get('page'),null);
 assert.equal(params.get('row'),'123');
 assert.equal(params.get('sheet'),'Test ledger');
 assert.equal(sourceLocation('DP123').get('page'),null);
});
test('PDF ranges open their first cited page; plural rows and absolute cells resolve',()=>{
 assert.equal(sourceLocation('pp. 6–13','PDF').get('page'),'6');
 assert.equal(sourceLocation('Page 25','PDF').get('page'),'25');
 assert.equal(sourceLocation('Rates!rows 9–14','XLSX').get('row'),'9');
 const cell=sourceLocation("'Rates sheet'!$DP$42",'XLSX');
 assert.equal(cell.get('row'),'42');
 assert.equal(cell.get('sheet'),'Rates sheet');
 assert.equal(sourceLocation('').size,0);
});
test('document text and public links cannot inject markup or script URLs',()=>{
 assert.equal(esc('<img src=x onerror="alert(1)">'),'&lt;img src=x onerror=&quot;alert(1)&quot;&gt;');
 assert.equal(safeUrl('javascript:alert(1)'),'#');
 assert.equal(safeUrl('data:text/html,test'),'#');
 assert.equal(safeUrl('https://example.com/source.pdf'),'https://example.com/source.pdf');
});

test('search-result locators preserve workbook sheet, text-line and DOCX context',()=>{
 const sheet=sourceLocation('Hidden rates · rows 4–12','XLSX');
 assert.equal(sheet.get('sheet'),'Hidden rates');
 assert.equal(sheet.get('row'),'4');
 const lines=sourceLocation('Lines 80–104','TXT');
 assert.equal(lines.get('row'),'80');
 assert.equal(lines.get('sheet'),null);
 for(const locator of ['Paragraph 7','Table 2 · row 3']){
  const word=sourceLocation(locator,'DOCX');
  assert.equal(word.get('locator'),locator);
  assert.equal(word.get('row'),null);
  assert.equal(word.get('sheet'),null);
 }
 assert.equal(sourceLocation('CSV rows 20–40','CSV').get('sheet'),null);
});
