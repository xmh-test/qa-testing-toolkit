import 'package:flutter/material.dart';

void main() => runApp(const DraftApp());

class DraftApp extends StatelessWidget {
  const DraftApp({super.key});

  @override
  Widget build(BuildContext context) => const MaterialApp(home: _Editor());
}

class _Editor extends StatefulWidget {
  const _Editor();
  @override
  State<_Editor> createState() => _EditorState();
}

class _EditorState extends State<_Editor> {
  final field = TextEditingController();
  String saved = '';
  bool editing = true;

  @override
  void dispose() {
    field.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Column(
        children: editing
            ? [
                TextField(
                  key: const ValueKey('draft.name'),
                  decoration: const InputDecoration(hintText: '填写名称'),
                  controller: field,
                  onChanged: (_) => setState(() {}),
                ),
                ElevatedButton(
                  key: const ValueKey('draft.save'),
                  onPressed: field.text.isEmpty
                      ? null
                      : () => setState(() {
                          saved = field.text;
                          field.clear();
                          editing = false;
                        }),
                  child: const Text('保存'),
                ),
              ]
            : [
                TextButton(
                  key: const ValueKey('draft.reopen'),
                  onPressed: () => setState(() {
                    field.text = saved;
                    editing = true;
                  }),
                  child: Text(saved),
                ),
              ],
      ),
    ),
  );
}
