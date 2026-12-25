import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:watmap/frontend/pages/settings_page/pages/message_us/message_us_page.dart';
import 'package:watmap/frontend/pages/settings_page/pages/report_route/report_route_page.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

part 'components/group_tile.dart';
part 'components/info_view.dart';

class SettingsPage extends StatelessWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: LayoutBuilder(
        builder: (context, constraints) {
          final horizontalPadding = AppBreakpoints.pageHorizontalPadding(
            constraints.maxWidth,
          );

          return CustomScrollView(
            slivers: [
              const SliverAppBar.large(
                title: Text('Settings'),
              ),
              SliverToBoxAdapter(
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(
                      maxWidth: AppBreakpoints.contentMaxWidth,
                    ),
                    child: Padding(
                      padding: EdgeInsets.fromLTRB(
                        horizontalPadding,
                        AppSpacing.sm,
                        horizontalPadding,
                        AppSpacing.xl + MediaQuery.paddingOf(context).bottom,
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          GroupedTile(
                            title: 'Contribute',
                            children: [
                              ListTile(
                                leading: const Icon(
                                  Icons.add_location_alt_outlined,
                                ),
                                title: const Text(
                                  'Tell us an undiscovered route',
                                ),
                                subtitle: const Text(
                                  'Opens a prefilled GitHub issue',
                                ),
                                trailing: const Icon(
                                  Icons.chevron_right_rounded,
                                ),
                                onTap: () {
                                  Navigator.push(
                                    context,
                                    MaterialPageRoute(
                                      builder:
                                          (context) => const ReportRoutePage(),
                                    ),
                                  );
                                },
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.lg),
                          GroupedTile(
                            title: 'About',
                            children: [
                              ListTile(
                                leading: const Icon(Icons.info_outline_rounded),
                                title: const Text('Software information'),
                                trailing: const Icon(
                                  Icons.chevron_right_rounded,
                                ),
                                onTap: () {
                                  Navigator.push(
                                    context,
                                    MaterialPageRoute(
                                      builder: (context) => const InfoView(),
                                    ),
                                  );
                                },
                              ),
                              ListTile(
                                leading: const Icon(Icons.feedback_outlined),
                                title: const Text('Send us a message'),
                                subtitle: const Text('Opens a GitHub issue'),
                                trailing: const Icon(
                                  Icons.chevron_right_rounded,
                                ),
                                onTap: () {
                                  Navigator.push(
                                    context,
                                    MaterialPageRoute(
                                      builder:
                                          (context) => const MessageUsPage(),
                                    ),
                                  );
                                },
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}
